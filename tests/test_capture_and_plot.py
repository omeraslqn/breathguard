"""Test the headless Telemetry v1 capture and comparison commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.capture_telemetry import summarize


def packet(src: str, t: float, lateness: int, misses: int, ai_us: int, *events: str) -> dict[str, Any]:
    return {
        "src": src, "mode": "live", "t": t, "lateness_us_p99": lateness, "deadline_misses": misses,
        "p_aw": [5.0] * 20, "flow": [0.0] * 20, "vol": [0.4] * 20, "phase": [0] * 20,
        "ai": {"label": "normal", "conf": 0.9, "inference_us": ai_us,
               "status": "online" if ai_us else "warming_up"},
        "events": list(events),
    }


def test_summary_metrics() -> None:
    packets = [packet("linux", i / 50, 12, 1, 0) for i in range(1, 100)]
    packets += [packet("linux", 2.02, 2400, 13, 65, "faults_cleared"),
                packet("linux", 2.00, 1100, 12, 30, "cpu_hog_started")]
    assert summarize(packets) == {
        "packet_count": 101, "sample_count": 2020,
        "p50_us": 12, "p99_us": 1100, "max_us": 2400, "total_deadline_misses": 13,
        "ai_inference_p50_us": 47.5, "ai_inference_max_us": 65,
        "events": [{"t": 2.00, "event": "cpu_hog_started"}, {"t": 2.02, "event": "faults_cleared"}],
    }


def test_summary_without_timings() -> None:
    summary = summarize([])
    assert summary["packet_count"] == summary["sample_count"] == 0
    assert summary["p99_us"] is None
    assert summary["total_deadline_misses"] is None
    summary = summarize([packet("qnx", 0.019, 0, 0, 0)])
    assert summary["p99_us"] == summary["total_deadline_misses"] == 0
    assert summary["ai_inference_p50_us"] is None
    assert summary["ai_inference_max_us"] is None


@pytest.mark.parametrize("terminate", [False, pytest.param(True, marks=pytest.mark.skipif(
    os.name == "nt", reason="Windows terminate does not send SIGTERM"))])
def test_capture_udp_and_clear(tmp_path: Path, terminate: bool) -> None:
    raw = tmp_path / "linux.jsonl"
    summary = tmp_path / "linux.json"
    packets = [packet("linux", 0.019, 5, 0, 0), packet("linux", 0.039, 1001, 1, 50, "cpu_hog_started")]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
        try:
            peer.bind(("127.0.0.1", 0))
        except PermissionError:
            pytest.skip("environment does not allow UDP loopback binds")
        peer.settimeout(5)
        with subprocess.Popen(
            [sys.executable, str(ROOT / "scripts/capture_telemetry.py"), "--host", "127.0.0.1",
             "--port", "0", "--duration", "2", "--out", str(raw), "--summary", str(summary),
             "--fault", "cpu_hog", "--fault-port", str(peer.getsockname()[1]), "--fault-at", "0.05"],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as proc:
            try:
                ready = proc.stdout.readline()
                assert ready.startswith("Listening on 127.0.0.1:"), proc.stderr.read()
                address = ("127.0.0.1", int(ready.rsplit(":", 1)[1]))
                peer.sendto(b"not JSON\n" + json.dumps(packets[0]).encode(), address)
                assert json.loads(peer.recv(256)) == {"cmd": "cpu_hog"}
                peer.sendto(json.dumps(packets[1]).encode(), address)
                if terminate:
                    # The second packet must be written before asking the process to stop.
                    until = time.monotonic() + 1.0
                    while "cpu_hog_started" not in raw.read_text() and time.monotonic() < until:
                        time.sleep(0.01)
                    proc.terminate()
                assert json.loads(peer.recv(256)) == {"cmd": "clear"}
                _, stderr = proc.communicate(timeout=5)
                assert proc.returncode == 0, stderr
            finally:
                if proc.poll() is None:
                    proc.kill()

    assert [json.loads(line) for line in raw.read_text().splitlines()] == packets
    assert json.loads(summary.read_text()) == {
        "packet_count": 2, "sample_count": 40,
        "p50_us": 503, "p99_us": 1001, "max_us": 1001, "total_deadline_misses": 1,
        "ai_inference_p50_us": 50, "ai_inference_max_us": 50,
        "events": [{"t": 0.039, "event": "cpu_hog_started"}],
    }


def test_plot_comparison_writes_full_hd_png(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    for source, packets in {
        "qnx": [packet("qnx", 0.02, 0, 0, 0), packet("qnx", 5.02, 35, 0, 30, "cpu_hog_started"),
                packet("qnx", 7.02, 37, 0, 22)],
        "linux": [packet("linux", 0.02, 200, 0, 0), packet("linux", 5.06, 1300, 2, 50, "cpu_hog_started"),
                  packet("linux", 7.02, 2500, 8, 60)],
    }.items():
        (tmp_path / f"{source}.jsonl").write_text("".join(json.dumps(p) + "\n" for p in packets))
    out = tmp_path / "comparison.png"
    env = {**os.environ, "MPLBACKEND": "svg", "MPLCONFIGDIR": str(tmp_path / "mplconfig")}
    env.pop("DISPLAY", None)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/plot_comparison.py"), "--qnx", str(tmp_path / "qnx.jsonl"),
         "--linux", str(tmp_path / "linux.jsonl"), "--title", "Timing under CPU load", "--out", str(out)],
        env=env, check=False, text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    png = out.read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert struct.unpack(">II", png[16:24]) == (1920, 1080)
    assert b"IDAT" in png and len(png) > 1000
