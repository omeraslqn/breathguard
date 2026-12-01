"""Tests for core/src/bg_live_demo.c: live Telemetry v1 over UDP and fault commands."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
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


def _build_demo(build: Path, *options: str) -> Path:
    cmake = shutil.which("cmake")
    if not cmake:
        pytest.skip("cmake required to build bg_live_demo")
    subprocess.run([cmake, "-S", str(ROOT), "-B", str(build), *options], check=True)
    subprocess.run([cmake, "--build", str(build), "--target", "bg_live_demo"], check=True)
    return build / "bg_live_demo"


@pytest.fixture(scope="session")
def demo_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    env = os.environ.get("BG_LIVE_DEMO_BIN")
    return Path(env) if env else _build_demo(tmp_path_factory.mktemp("bg_live_build"))


@pytest.fixture(scope="session")
def offline_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _build_demo(tmp_path_factory.mktemp("bg_live_offline"), "-DBG_LIVE_USE_STUDENT=OFF")


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def read_packets(
    rx: socket.socket, proc: subprocess.Popen[str], src: str, deadline: float
) -> Iterator[dict[str, Any]]:
    previous_tick = -bridge.BATCH_SAMPLES
    previous_misses = 0
    while time.monotonic() < deadline:
        try:
            data = rx.recv(65535)
        except socket.timeout:
            if proc.poll() is not None:
                return
            continue
        pkt = json.loads(data)
        assert bridge.validate_telemetry_packet(pkt) is not None, pkt
        assert pkt["mode"] == "live" and pkt["src"] == src
        tick = round(pkt["t"] * bridge.SAMPLE_RATE)
        assert tick - previous_tick >= bridge.BATCH_SAMPLES
        assert pkt["deadline_misses"] - previous_misses >= len(pkt["deadline_miss_times_s"])
        assert pkt["ai"]["label"] in AI_LABELS
        previous_tick, previous_misses = tick, pkt["deadline_misses"]
        yield pkt
    pytest.fail("timed out waiting for telemetry")


@contextmanager
def live_demo(
    binary: Path, duration: float, src: str = "linux"
) -> Iterator[tuple[Iterator[dict[str, Any]], Callable[[bytes], int], subprocess.Popen[str]]]:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx:
        rx.bind(("127.0.0.1", 0))
        rx.settimeout(0.1)
        fault_addr = ("127.0.0.1", _free_udp_port())
        proc = subprocess.Popen(
            [str(binary), "--src", src, "--port", str(rx.getsockname()[1]),
             "--fault-port", str(fault_addr[1]), "--duration", str(duration)],
            stderr=subprocess.PIPE, text=True,
        )
        try:
            packets = read_packets(rx, proc, src, time.monotonic() + duration + 8)
            yield packets, lambda data: rx.sendto(data, fault_addr), proc
            _, stderr = proc.communicate(timeout=3)
            assert proc.returncode == 0, stderr
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def test_streams_valid_live_telemetry(demo_bin: Path) -> None:
    with live_demo(demo_bin, 1.5) as (stream, _, _proc):
        packets = list(stream)
    assert len(packets) >= 40  # 50 packets/s nominal, allow for UDP and scheduling loss
    assert any(any(p["phase"]) for p in packets), "controller never entered inspiration"
    assert max(max(p["p_aw"]) for p in packets) > 10.0


def test_src_qnx_label_is_forwarded(demo_bin: Path) -> None:
    with live_demo(demo_bin, 0.5, src="qnx") as (stream, _, _proc):
        assert list(stream)


@pytest.mark.skipif(not (ROOT / "colab/export/student_v1.h").exists(), reason="student export absent")
def test_kill_ai_after_online(demo_bin: Path) -> None:
    with live_demo(demo_bin, 0) as (stream, send, proc):
        assert next(stream)["ai"]["status"] == "warming_up"
        online = next(p for p in stream if p["ai"]["status"] == "online")
        assert online["t"] >= 2.999  # first 3,000 samples start at t=0
        assert online["ai"]["inference_us"] > 0 and online["ai"]["label"] != "warming_up"
        send(b'{"cmd":"kill_ai"}')
        paused = next(p for p in stream if "ai_paused_sim" in p["events"])
        assert paused["ai"]["status"] == "restarting" and paused["ai"]["inference_us"] == 0
        resumed = next(p for p in stream if "ai_resumed_sim" in p["events"])
        assert resumed["ai"]["status"] == "online"
        proc.terminate()


def test_model_free_build_stays_offline(offline_bin: Path) -> None:
    with live_demo(offline_bin, 3.2) as (stream, _, _proc):
        packets = list(stream)
    assert packets[-1]["t"] >= 3
    assert all(p["ai"]["status"] == "offline" and p["ai"]["inference_us"] == 0 for p in packets)


def test_only_complete_command_objects_take_effect(demo_bin: Path) -> None:
    with live_demo(demo_bin, 0) as (stream, send, proc):
        next(stream)
        command = b'{"cmd":"mem_pressure"}'
        for invalid in (b"noise" + command, command + b"junk", command[:-1],
                        b'{"nested":' + command + b'}', b'{"cmd":0,"x":"mem_pressure"}',
                        b'{"cmd":"mem_pressure","cmd":"clear"}', b'{"cmd":"unknown"}',
                        command + b"\0junk", command + b" " * 256 + b"junk"):
            send(invalid)
        send(b' { "cmd" : "cpu_hog" }\n')
        for p in stream:
            assert all(e == "cpu_hog_started" or e.startswith("samples_dropped:") for e in p["events"])
            if "cpu_hog_started" in p["events"]:
                break
        else:
            pytest.fail("CPU hog did not start")
        send(b'{"cmd":"clear"}')
        assert next(p for p in stream if "faults_cleared" in p["events"])
        proc.terminate()


def test_sigterm_stops_unbounded_run_with_active_faults(demo_bin: Path) -> None:
    with live_demo(demo_bin, 0) as (stream, send, proc):
        next(stream)
        send(b'{"cmd":"mem_pressure"}')
        send(b'{"cmd":"cpu_hog"}')
        active = set()
        for p in stream:
            active.update(p["events"])
            if {"mem_pressure_started", "cpu_hog_started"} <= active:
                break
        else:
            pytest.fail("faults did not start")
        proc.terminate()
        assert proc.wait(timeout=3) == 0


@pytest.mark.parametrize("args", [["--src", "mars"], ["--port", "0"], ["--bogus", "1"], ["--duration"]])
def test_bad_arguments_exit_with_usage(demo_bin: Path, args: list[str]) -> None:
    result = subprocess.run([str(demo_bin), *args], capture_output=True, text=True, timeout=5)
    assert result.returncode == 2
    assert "usage" in result.stderr


def test_fault_bind_requires_ipv4(demo_bin: Path) -> None:
    result = subprocess.run([str(demo_bin), "--fault-bind", "localhost"], capture_output=True, text=True, timeout=3)
    assert result.returncode == 2
    assert "--fault-bind" in result.stderr


def test_sub_millisecond_duration_does_not_run_forever(demo_bin: Path) -> None:
    result = subprocess.run(
        [str(demo_bin), "--port", str(_free_udp_port()),
         "--fault-port", str(_free_udp_port()), "--duration", "0.0005"],
        capture_output=True, text=True, timeout=3,
    )
    assert result.returncode == 0, result.stderr
