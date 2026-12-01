"""Tests for core/src/bg_live_demo.c: live Telemetry v1 over UDP and fault commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
pytest.importorskip("websockets")
import bridge

AI_LABELS = {"warming_up", "normal", "ineffective_effort", "double_trigger", "premature_cycling", "delayed_cycling"}


@pytest.fixture(scope="session")
def demo_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    env = os.environ.get("BG_LIVE_DEMO_BIN")
    if env:
        return Path(env)
    cmake = shutil.which("cmake")
    if not cmake:
        pytest.skip("cmake not found and BG_LIVE_DEMO_BIN not set")
    build = tmp_path_factory.mktemp("bg_live_build")
    subprocess.run([cmake, "-S", str(ROOT), "-B", str(build)], check=True, capture_output=True)
    subprocess.run([cmake, "--build", str(build), "--target", "bg_live_demo"], check=True, capture_output=True)
    return build / "bg_live_demo"


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_demo(
    demo_bin: Path,
    duration: float,
    commands: tuple[tuple[float, str], ...] = (),
    src: str = "linux",
) -> tuple[list[dict[str, Any]], subprocess.CompletedProcess[str]]:
    """Run the demo, send (delay_s, cmd) fault commands, return validated packets."""
    fault_port = _free_udp_port()
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(0.1)
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    proc = subprocess.Popen(
        [str(demo_bin), "--src", src, "--port", str(rx.getsockname()[1]),
         "--fault-port", str(fault_port), "--duration", str(duration)],
        stderr=subprocess.PIPE, text=True,
    )
    packets: list[dict[str, Any]] = []
    pending = sorted(commands)
    start = time.monotonic()
    cmd_start: float | None = None
    deadline = start + duration + 5.0
    try:
        while time.monotonic() < deadline:
            if cmd_start is not None:
                while pending and time.monotonic() - cmd_start >= pending[0][0]:
                    line = json.dumps({"cmd": pending.pop(0)[1]}) + "\n"
                    tx.sendto(line.encode(), ("127.0.0.1", fault_port))
            try:
                data = rx.recv(65535)
            except socket.timeout:
                if proc.poll() is not None:
                    break
                continue
            if cmd_start is None:
                cmd_start = time.monotonic()
            for line in data.decode().splitlines():
                packets.append(json.loads(line))
        _, stderr = proc.communicate(timeout=5)
    finally:
        if proc.poll() is None:
            proc.kill()
        rx.close()
        tx.close()
    return packets, subprocess.CompletedProcess(proc.args, proc.returncode, "", stderr)


def check_stream(packets: list[dict[str, Any]], src: str = "linux") -> None:
    assert packets
    previous_t = -1.0
    previous_misses = 0
    for pkt in packets:
        assert bridge.validate_telemetry_packet(pkt) is not None, pkt
        assert pkt["mode"] == "live"
        assert pkt["src"] == src
        assert pkt["t"] > previous_t
        assert pkt["deadline_misses"] >= previous_misses
        assert pkt["ai"]["label"] in AI_LABELS
        previous_t, previous_misses = pkt["t"], pkt["deadline_misses"]


def test_streams_valid_live_telemetry(demo_bin: Path) -> None:
    packets, result = run_demo(demo_bin, 1.5)
    assert result.returncode == 0, result.stderr
    assert len(packets) >= 40  # 50 packets/s nominal, allow for UDP and scheduling loss
    check_stream(packets)
    assert any(any(p["phase"]) for p in packets), "controller never entered inspiration"
    assert max(max(p["p_aw"]) for p in packets) > 10.0


def test_src_qnx_label_is_forwarded(demo_bin: Path) -> None:
    packets, result = run_demo(demo_bin, 0.5, src="qnx")
    assert result.returncode == 0, result.stderr
    check_stream(packets, src="qnx")


def test_kill_ai_and_clear_commands(demo_bin: Path) -> None:
    packets, result = run_demo(demo_bin, 2.0, ((0.3, "kill_ai"), (1.4, "cpu_hog"), (1.7, "clear")))
    assert result.returncode == 0, result.stderr
    check_stream(packets)
    events = [e for p in packets for e in p["events"]]
    assert events.index("ai_killed") < events.index("ai_restarted")
    assert "cpu_hog_started" in events and "faults_cleared" in events
    assert any(p["ai"]["status"] == "restarting" and p["ai"]["inference_us"] == 0 for p in packets)


def test_unknown_commands_are_ignored(demo_bin: Path) -> None:
    packets, result = run_demo(demo_bin, 0.6, ((0.1, "launch_missiles"), (0.2, "mem_pressure"), (0.4, "clear")))
    assert result.returncode == 0, result.stderr
    check_stream(packets)
    events = [e for p in packets for e in p["events"]]
    assert "mem_pressure_started" in events and "faults_cleared" in events
    assert not any("launch" in e for e in events)


def test_classifier_runs_after_first_three_second_window(demo_bin: Path) -> None:
    packets, result = run_demo(demo_bin, 3.6)
    assert result.returncode == 0, result.stderr
    check_stream(packets)
    online = [p for p in packets if p["ai"]["status"] == "online"]
    assert online, "no inference result after a 3 s window"
    assert all(p["ai"]["inference_us"] > 0 and p["ai"]["label"] != "warming_up" for p in online)
    assert packets[0]["ai"]["status"] == "warming_up"


@pytest.mark.parametrize("args", [["--src", "mars"], ["--port", "0"], ["--bogus", "1"], ["--duration"]])
def test_bad_arguments_exit_with_usage(demo_bin: Path, args: list[str]) -> None:
    result = subprocess.run([str(demo_bin), *args], capture_output=True, text=True, timeout=5)
    assert result.returncode == 2
    assert "usage" in result.stderr


def test_sub_millisecond_duration_does_not_run_forever(demo_bin: Path) -> None:
    result = subprocess.run(
        [str(demo_bin), "--port", str(_free_udp_port()),
         "--fault-port", str(_free_udp_port()), "--duration", "0.0005"],
        capture_output=True, text=True, timeout=3,
    )
    assert result.returncode == 0, result.stderr


def test_sigterm_stops_unbounded_run_cleanly(demo_bin: Path) -> None:
    fault_port = _free_udp_port()
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(0.5)
    proc = subprocess.Popen(
        [str(demo_bin), "--port", str(rx.getsockname()[1]),
         "--fault-port", str(fault_port), "--duration", "0"],
        stderr=subprocess.PIPE, text=True,
    )
    packets: list[dict[str, Any]] = []
    try:
        deadline = time.monotonic() + 3.0
        while len(packets) < 3 and time.monotonic() < deadline:
            data = rx.recv(65535)
            for line in data.decode().splitlines():
                packets.append(json.loads(line))
        proc.terminate()
        _, stderr = proc.communicate(timeout=3)
    finally:
        if proc.poll() is None:
            proc.kill()
        rx.close()
    assert proc.returncode == 0, stderr
    assert len(packets) >= 3
    check_stream(packets)
