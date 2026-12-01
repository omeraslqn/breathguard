"""Tests for dashboard/bridge.py telemetry replay, validation, and UDP <-> WebSocket relay."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import socket
import sys

import pytest
import websockets

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
import bridge


def _write_dummy_csv(path: Path, rows: int = 120) -> None:
    lines = ["t,p_aw,flow,vol,pmus,phase\n"]
    for i in range(rows):
        t = i * 0.001
        phase = 1 if (i % 100) < 40 else 0
        p_aw = 17.0 if phase else 5.0
        flow = 0.45 if phase else -0.25
        vol = 0.35 if phase else 0.05
        lines.append(f"{t:.3f},{p_aw},{flow},{vol},1.0,{phase}\n")
    path.write_text("".join(lines))


def test_replay_stream_schema_wrap_and_faults(tmp_path: Path) -> None:
    csv_path = tmp_path / "sim.csv"
    _write_dummy_csv(csv_path, rows=120)
    labels_path = csv_path.with_suffix(".labels.json")
    labels_path.write_text(json.dumps([{"start": 0.0, "end": 0.12, "label": "normal"}]))

    qnx = bridge.ReplayStream(csv_path, "qnx")
    linux = bridge.ReplayStream(csv_path, "linux")

    for _ in range(15):
        qp = qnx.next_packet()
        lp = linux.next_packet()

    assert qp["src"] == "qnx"
    assert qp["mode"] == "replay"
    assert qp["t"] == 0.299
    assert lp["src"] == "linux"
    assert qp["ai"]["label"] == "normal"
    for pkt in (qp, lp):
        assert len(pkt["p_aw"]) == 20
        assert len(pkt["flow"]) == 20
        assert len(pkt["vol"]) == 20
        assert len(pkt["phase"]) == 20
        assert isinstance(pkt["lateness_us_p99"], int)
        assert isinstance(pkt["deadline_misses"], int)
        assert set(pkt["ai"]).issuperset({"label", "conf", "inference_us", "status"})
        assert isinstance(pkt["events"], list)

    assert qp["deadline_misses"] == 0
    assert qp["deadline_miss_times_s"] == []
    assert lp["deadline_misses"] == 0
    assert lp["deadline_miss_times_s"] == []
    assert bridge.validate_telemetry_packet(lp) == lp

    qnx.apply_fault("kill_ai")
    linux.apply_fault("kill_ai")
    qp2 = qnx.next_packet()
    lp2 = linux.next_packet()
    assert qp2["deadline_misses"] == 0
    assert qp2["ai"]["status"] == "restarting"
    assert lp2["ai"]["status"] == "offline"

    linux.apply_fault("clear")
    lp3 = linux.next_packet()
    assert lp3["deadline_misses"] == 0
    assert lp3["deadline_miss_times_s"] == []
    assert lp3["ai"]["status"] == "online"


@pytest.mark.parametrize("fault", ["cpu_hog", "mem_pressure"])
def test_replay_shares_scenario_and_marks_each_held_tick(tmp_path: Path, fault: str) -> None:
    csv_path = tmp_path / "shared.csv"
    rows = ["t,p_aw,flow,vol,pmus,phase\n"]
    for tick in range(3101):
        phase = int(100 <= tick % 1000 < 500)
        rows.append(f"{tick / 1000},{17 if phase else 5},{tick / 10000},{tick / 10000},1,{phase}\n")
    csv_path.write_text("".join(rows))
    qnx = bridge.ReplayStream(csv_path, "qnx")
    linux = bridge.ReplayStream(csv_path, "linux")
    channels = ("p_aw", "flow", "vol", "phase")

    def waveforms(packet):
        return list(zip(*(packet[key] for key in channels)))

    for _ in range(4):
        qp, lp = qnx.next_packet(), linux.next_packet()
        assert qp["t"] == lp["t"]
        assert waveforms(qp) == waveforms(lp)
        assert lp["deadline_miss_times_s"] == []

    last_output = waveforms(lp)[-1]
    qnx.apply_fault(fault)
    linux.apply_fault(fault)
    qnx_phases, linux_phases = [], []
    total_misses = 0
    for first_tick in range(80, 3200, 20):
        qp, lp = qnx.next_packet(), linux.next_packet()
        assert qp["t"] == lp["t"] == (first_tick + 19) / 1000
        assert qp["deadline_misses"] == 0
        assert qp["deadline_miss_times_s"] == []
        assert bridge.validate_telemetry_packet(lp) == lp
        miss_times = set(lp["deadline_miss_times_s"])
        total_misses += len(miss_times)
        assert lp["deadline_misses"] == total_misses
        for offset, (baseline, actual) in enumerate(zip(waveforms(qp), waveforms(lp))):
            missed = (first_tick + offset) / 1000 in miss_times
            assert actual == (last_output if missed else baseline)
            last_output = actual
            qnx_phases.append(baseline[-1])
            linux_phases.append(actual[-1])

    assert total_misses > 0
    assert qnx_phases.index(1) == 20
    assert linux_phases.index(1) > 20  # first inspiration is late under load
    assert not any(linux_phases[2100 - 80:2500 - 80])  # third inspiration was missed

    linux.apply_fault("clear")
    qp, lp = qnx.next_packet(), linux.next_packet()
    assert qp["t"] == lp["t"]
    assert waveforms(qp) == waveforms(lp)
    assert lp["deadline_misses"] == 0
    assert lp["deadline_miss_times_s"] == []


def test_replay_lateness_p99_retains_stall_between_batches(tmp_path: Path) -> None:
    csv_path = tmp_path / "idle.csv"
    csv_path.write_text("t,p_aw,flow,vol,pmus,phase\n" + "0,5,0,0,0,0\n" * 20)
    linux = bridge.ReplayStream(csv_path, "linux")
    for _ in range(500):
        assert linux.next_packet()["lateness_us_p99"] < 400

    linux.apply_fault("cpu_hog")
    for _ in range(10):
        packet = linux.next_packet()
    assert packet["deadline_misses"] == 180
    assert packet["deadline_miss_times_s"] == []
    # Exactly 100 samples rank above this value in the last 10,000 ticks.
    assert packet["lateness_us_p99"] == 80_000

    linux.apply_fault("clear")
    assert linux.next_packet()["lateness_us_p99"] < 400


def test_standalone_replay_wrap_matches_across_laps(tmp_path: Path) -> None:
    # 120 rows == 6 packets per lap; no .labels.json sidecar.
    csv_path = tmp_path / "standalone.csv"
    lines = ["t,p_aw,flow,vol,pmus,phase\n"]
    for i in range(120):
        t = i * 0.001
        phase = 1 if i < 90 else 0
        lines.append(f"{t:.3f},{17.0 if phase else 5.0},0.4,0.3,9.0,{phase}\n")
    csv_path.write_text("".join(lines))

    stream = bridge.ReplayStream(csv_path, "qnx")
    lap1 = [stream.next_packet() for _ in range(6)]
    lap2 = [stream.next_packet() for _ in range(6)]
    for p1, p2 in zip(lap1, lap2):
        assert p1["p_aw"] == p2["p_aw"]
        assert p1["ai"]["label"] == p2["ai"]["label"]


def test_validation_rejects_malformed_inputs() -> None:
    assert bridge.validate_command({"cmd": "cpu_hog"}) == {"cmd": "cpu_hog"}
    assert bridge.validate_command({"cmd": None}) is None
    assert bridge.validate_command({"cmd": "rm_rf"}) is None
    assert bridge.validate_command(None) is None

    valid_pkt = {
        "src": "qnx",
        "t": 0.02,
        "p_aw": [5.0] * 20,
        "flow": [0.0] * 20,
        "vol": [0.0] * 20,
        "phase": [0] * 20,
        "lateness_us_p99": 18,
        "deadline_misses": 0,
        "ai": {"label": "normal", "conf": 0.99, "inference_us": 210},
        "events": [],
    }
    assert bridge.validate_telemetry_packet(valid_pkt) is not None
    assert bridge.validate_telemetry_packet(None) is None
    assert bridge.validate_telemetry_packet({"src": []}) is None
    assert bridge.validate_telemetry_packet({"src": "qnx"}) is None
    assert bridge.validate_telemetry_packet(dict(valid_pkt, t=10**400)) is None
    assert bridge.validate_telemetry_packet(dict(valid_pkt, flow=[0.0] * 19)) is None
    assert bridge.validate_telemetry_packet(dict(valid_pkt, lateness_us_p99=float("nan"))) is None
    assert bridge.validate_telemetry_packet(dict(valid_pkt, phase=[2] * 20)) is None

    timed_pkt = dict(valid_pkt, src="linux", deadline_misses=2)
    assert bridge.validate_telemetry_packet(dict(timed_pkt, deadline_miss_times_s=[0.001, 0.020]))
    for bad_times in (None, [True], [float("nan")], [0.0], [0.021], [0.015, 0.015], [0.01, 0.005], [0.01, 0.015, 0.02]):
        assert bridge.validate_telemetry_packet(dict(timed_pkt, deadline_miss_times_s=bad_times)) is None


def test_udp_and_ws_relay() -> None:
    async def run() -> None:
        udp_probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp_probe.bind(("127.0.0.1", 0))
        udp_port = udp_probe.getsockname()[1]
        udp_probe.close()

        cmd_rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        cmd_rx.bind(("127.0.0.1", 0))
        cmd_rx.setblocking(False)
        cmd_port = cmd_rx.getsockname()[1]

        ws_probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        ws_probe.bind(("127.0.0.1", 0))
        ws_port = ws_probe.getsockname()[1]
        ws_probe.close()

        server = bridge.BridgeServer("127.0.0.1", udp_port, "127.0.0.1", ws_port, "127.0.0.1", cmd_port)
        task = asyncio.create_task(server.run())
        await asyncio.sleep(0.15)

        try:
            async with websockets.connect(f"ws://127.0.0.1:{ws_port}") as ws:
                tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                pkt = {
                    "src": "linux",
                    "t": 0.02,
                    "p_aw": [5.0] * 20,
                    "flow": [0.0] * 20,
                    "vol": [0.0] * 20,
                    "phase": [0] * 20,
                    "lateness_us_p99": 18,
                    "deadline_misses": 1,
                    "deadline_miss_times_s": [0.018],
                    "ai": {"label": "normal", "conf": 0.99, "inference_us": 210},
                    "events": [],
                }
                # Malformed datagrams including unhashable src=[], OverflowError (10**400),
                # and Python JSON int-digit limit ValueError must not break the UDP loop.
                huge_digits = "9" * 5000
                tx.sendto(
                    (f'null\n{{"src":[]}}\n{{"t":{10**400}}}\n{{"t":{huge_digits}}}\n').encode("utf-8"),
                    ("127.0.0.1", udp_port),
                )
                tx.sendto((json.dumps(pkt) + "\n").encode("utf-8"), ("127.0.0.1", udp_port))
                tx.close()

                received = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                assert received == pkt

                await ws.send(json.dumps({"cmd": None}))
                await ws.send(json.dumps({"cmd": "cpu_hog"}))
                loop = asyncio.get_running_loop()
                cmd_data = await asyncio.wait_for(loop.sock_recv(cmd_rx, 1024), timeout=2.0)
                assert json.loads(cmd_data.decode("utf-8")) == {"cmd": "cpu_hog"}
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            cmd_rx.close()
            server.cmd_sock.close()

    asyncio.run(run())
