"""BreathGuard UDP <-> WebSocket bridge and deterministic CSV replay server.

Telemetry v1 (UDP port 5005, 20 ms packets, 20 samples @ 1 kHz):
{
  "src": "qnx" | "linux",
  "t": float,          # timestamp of the last sample in the 20-sample batch (s)
  "p_aw": [float x 20],
  "flow": [float x 20],
  "vol": [float x 20],
  "phase": [int x 20],
  "lateness_us_p99": int,           # trailing 10 s in replay
  "deadline_misses": int,
  "deadline_miss_times_s": [float],  # optional, per-sample timestamps within this batch
  "ai": {"label": str, "conf": float, "inference_us": int, "status": str},
  "events": [str],
  "mode": "live" | "replay"
}
"""
from __future__ import annotations

import argparse
import asyncio
from collections import deque
import csv
import json
import math
from pathlib import Path
import socket
import time
from typing import Any

BATCH_SAMPLES = 20
SAMPLE_RATE = 1000
TICK_SEC = BATCH_SAMPLES / SAMPLE_RATE
LATENESS_WINDOW_SAMPLES = 10 * SAMPLE_RATE
STALL_SAMPLES = 180
STALL_SPACING_SAMPLES = 1400
VALID_SRCS = frozenset({"qnx", "linux"})
VALID_CMDS = frozenset({"cpu_hog", "kill_ai", "mem_pressure", "clear"})


def _is_finite_number(val: Any) -> bool:
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        return False
    try:
        return math.isfinite(val)
    except OverflowError:
        return False


def validate_telemetry_packet(obj: Any) -> dict[str, Any] | None:
    """Validate incoming Telemetry v1 JSON object without raising; return dict or None."""
    if not isinstance(obj, dict):
        return None
    src = obj.get("src")
    if not isinstance(src, str) or src not in VALID_SRCS:
        return None
    t = obj.get("t")
    if not _is_finite_number(t):
        return None

    for key in ("p_aw", "flow", "vol"):
        arr = obj.get(key)
        if not isinstance(arr, list) or len(arr) != BATCH_SAMPLES:
            return None
        if not all(_is_finite_number(v) for v in arr):
            return None

    phase = obj.get("phase")
    if not isinstance(phase, list) or len(phase) != BATCH_SAMPLES:
        return None
    if not all(isinstance(v, int) and not isinstance(v, bool) and v in (0, 1) for v in phase):
        return None

    lateness = obj.get("lateness_us_p99")
    misses = obj.get("deadline_misses")
    ai = obj.get("ai")
    events = obj.get("events")
    if not _is_finite_number(lateness) or lateness < 0:
        return None
    if not isinstance(misses, int) or isinstance(misses, bool) or misses < 0:
        return None
    miss_times = obj.get("deadline_miss_times_s", [])
    if not isinstance(miss_times, list) or len(miss_times) > min(misses, BATCH_SAMPLES):
        return None
    previous = t - TICK_SEC
    for timestamp in miss_times:
        if not _is_finite_number(timestamp) or not previous < timestamp <= t:
            return None
        previous = timestamp
    if not isinstance(ai, dict) or not isinstance(ai.get("label"), str):
        return None
    conf = ai.get("conf")
    inf_us = ai.get("inference_us")
    if not _is_finite_number(conf) or not (0.0 <= conf <= 1.0):
        return None
    if not _is_finite_number(inf_us) or inf_us < 0:
        return None
    if not isinstance(events, list) or not all(isinstance(e, str) for e in events):
        return None
    return obj


def validate_command(obj: Any) -> dict[str, str] | None:
    """Validate incoming WebSocket fault command."""
    if not isinstance(obj, dict):
        return None
    cmd = obj.get("cmd")
    if not isinstance(cmd, str) or cmd not in VALID_CMDS:
        return None
    return {"cmd": cmd}


class ReplayStream:
    """Streams bg_sim_cli CSV rows in 20-sample (20 ms) Telemetry v1 packets."""

    def __init__(self, csv_path: Path, src: str) -> None:
        self.src = src
        self.rows = self._load_csv(csv_path)
        self.breath_labels = self._load_labels(csv_path.with_suffix(".labels.json"))
        self.tick = 0
        self.deadline_misses = 0
        self.lateness_us: deque[int] = deque(maxlen=LATENESS_WINDOW_SAMPLES)
        self.displayed = self.rows[0]
        self.stall_until = 0
        self.next_stall_tick = 0
        self.loaded_breaths = 0
        self.last_phase = 0
        self.insp_start_t: float | None = None
        self.breath_pmus_peak = 0.0
        self.ai_label = "normal"
        self.ai_conf = 0.96
        self.ai_restarting_until = 0.0
        self.ai_killed = False
        self.load_active = False
        self.pending_events: list[str] = []

    @staticmethod
    def _load_csv(csv_path: Path) -> list[tuple[float, float, float, float, float, int]]:
        rows: list[tuple[float, float, float, float, float, int]] = []
        with csv_path.open("r", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                rows.append((
                    float(row["t"]),
                    float(row["p_aw"]),
                    float(row["flow"]),
                    float(row["vol"]),
                    float(row["pmus"]),
                    int(float(row["phase"])),
                ))
        if len(rows) < BATCH_SAMPLES:
            raise ValueError(f"{csv_path} needs at least {BATCH_SAMPLES} rows, got {len(rows)}")
        return rows

    @staticmethod
    def _load_labels(labels_path: Path) -> list[tuple[float, float, str]] | None:
        if not labels_path.exists():
            return None
        raw = json.loads(labels_path.read_text())
        return [(float(b["start"]), float(b["end"]), str(b["label"])) for b in raw]

    def apply_fault(self, cmd: str) -> None:
        if cmd == "clear":
            self.load_active = False
            self.ai_killed = False
            self.ai_restarting_until = 0.0
            self.lateness_us.clear()
            if self.src == "linux":
                self.deadline_misses = 0
                self.stall_until = self.next_stall_tick = self.tick
                self.loaded_breaths = 0
            self.pending_events.append(f"{self.src}: faults reset")
        elif cmd == "kill_ai":
            if self.src == "qnx":
                self.ai_restarting_until = self.tick / SAMPLE_RATE + 0.4
                self.pending_events.append("qnx: supervisor restart simulated")
            else:
                self.ai_killed = True
                self.pending_events.append("linux: AI process stopped (no auto-restart)")
        elif cmd in ("cpu_hog", "mem_pressure"):
            self.load_active = True
            self.pending_events.append(f"{self.src}: fault injected ({cmd})")

    def _label_from_sidecar(self, t_raw: float) -> str | None:
        if not self.breath_labels:
            return None
        for start, end, label in self.breath_labels:
            if start <= t_raw <= end:
                return label
        return None

    def _update_ai_on_cycle(self, insp_dur: float, pmus_peak: float) -> None:
        if insp_dur < 0.72:
            self.ai_label, self.ai_conf = "normal", 0.96
        elif insp_dur > 1.15:
            self.ai_label, self.ai_conf = "delayed_cycling", 0.94
        elif pmus_peak > 7.5:
            self.ai_label, self.ai_conf = "premature_cycling", 0.91
        else:
            self.ai_label, self.ai_conf = "normal", 0.95

    def _schedule_stall(self, tick: int, idx: int, starts_breath: bool) -> None:
        if self.src != "linux" or not self.load_active:
            return

        # Occasionally hold through an entire inspiration so the missed breath is visible.
        if starts_breath:
            self.loaded_breaths += 1
            if self.loaded_breaths % 3 == 0:
                end = idx + 1
                while end < len(self.rows) and self.rows[end][-1] == 1:
                    end += 1
                self.stall_until = max(self.stall_until, tick + end - idx)
                self.next_stall_tick = self.stall_until + STALL_SPACING_SAMPLES
        if tick >= self.stall_until and (starts_breath or tick >= self.next_stall_tick):
            self.stall_until = tick + STALL_SAMPLES
            self.next_stall_tick = tick + STALL_SPACING_SAMPLES

    def next_packet(self) -> dict[str, Any]:
        p_aw: list[float] = []
        flow: list[float] = []
        vol: list[float] = []
        phase: list[int] = []
        miss_times: list[float] = []
        step_idx = self.tick // BATCH_SAMPLES + 1
        baseline_us = 18 + (step_idx % 5) if self.src == "qnx" else 240 + (step_idx % 9) * 14

        for tick in range(self.tick, self.tick + BATCH_SAMPLES):
            idx = tick % len(self.rows)
            row = self.rows[idx]
            t_raw, _, _, _, pmus, ph = row
            # Advance the shared scenario clock even when Linux holds its last output.
            self._schedule_stall(tick, idx, ph == 1 and self.rows[idx - 1][-1] == 0)
            if tick < self.stall_until:
                miss_times.append(tick / SAMPLE_RATE)
                self.lateness_us.append((self.stall_until - tick) * (1_000_000 // SAMPLE_RATE))
            else:
                self.lateness_us.append(baseline_us)
                self.displayed = row
            _, p, fl, v, _, displayed_phase = self.displayed

            if idx == 0:
                self.insp_start_t = None
                self.breath_pmus_peak = 0.0
                self.last_phase = 0
                self.ai_label = "normal"
                self.ai_conf = 0.96
            if self.breath_labels is not None:
                sidecar_label = self._label_from_sidecar(t_raw)
                if sidecar_label is not None:
                    self.ai_label = sidecar_label
                    self.ai_conf = 0.95
            else:
                if ph == 1 and self.last_phase == 0:
                    self.insp_start_t = t_raw
                    self.breath_pmus_peak = 0.0
                elif ph == 0 and self.last_phase == 1 and self.insp_start_t is not None:
                    self._update_ai_on_cycle(max(0.05, t_raw - self.insp_start_t), self.breath_pmus_peak)
                    self.insp_start_t = None
                if ph == 1:
                    self.breath_pmus_peak = max(self.breath_pmus_peak, pmus)

            self.last_phase = ph
            p_aw.append(round(p, 4))
            flow.append(round(fl, 4))
            vol.append(round(v, 4))
            phase.append(displayed_phase)

        self.tick += BATCH_SAMPLES
        batch_end_t = (self.tick - 1) / SAMPLE_RATE
        # Nearest-rank p99 over samples, so a stall remains visible between bursts.
        p99_rank = math.ceil(0.99 * len(self.lateness_us))
        lateness_us_p99 = sorted(self.lateness_us)[p99_rank - 1]
        self.deadline_misses += len(miss_times)

        if self.src == "qnx":
            ai_status = "restarting" if self.tick / SAMPLE_RATE < self.ai_restarting_until else "online"
            ai_us = 225 + (step_idx % 4) * 12
        else:
            ai_status = "offline" if self.ai_killed else "online"
            ai_us = 0 if self.ai_killed else 260 + (step_idx % 7) * 28

        events = self.pending_events[-4:]
        self.pending_events.clear()
        return {
            "src": self.src,
            "mode": "replay",
            "t": batch_end_t,
            "p_aw": p_aw,
            "flow": flow,
            "vol": vol,
            "phase": phase,
            "lateness_us_p99": lateness_us_p99,
            "deadline_misses": self.deadline_misses,
            "deadline_miss_times_s": miss_times,
            "ai": {
                "label": self.ai_label,
                "conf": round(self.ai_conf, 2),
                "inference_us": ai_us,
                "status": ai_status,
            },
            "events": events,
        }


class BridgeServer:
    """Broadcasts Telemetry v1 JSON packets over WebSocket and relays fault commands to UDP."""

    def __init__(
        self,
        udp_host: str,
        udp_port: int,
        ws_host: str,
        ws_port: int,
        cmd_host: str,
        cmd_port: int,
        streams: list[ReplayStream] | None = None,
        extra_cmd_targets: list[tuple[str, int]] | None = None,
    ) -> None:
        self.udp_host = udp_host
        self.udp_port = udp_port
        self.ws_host = ws_host
        self.ws_port = ws_port
        self.cmd_host = cmd_host
        self.cmd_port = cmd_port
        self.cmd_targets = [(cmd_host, cmd_port), *(extra_cmd_targets or [])]
        self.streams = streams or []
        self.clients: set[Any] = set()
        self.cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_sock: socket.socket | None = None

    def send_command_udp(self, payload: dict[str, Any]) -> None:
        line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        for target in self.cmd_targets:
            try:
                self.cmd_sock.sendto(line, target)
            except OSError as exc:  # one unreachable target must not block the others
                print(f"[bridge] command to {target[0]}:{target[1]} failed: {exc}", flush=True)

    async def broadcast(self, message: str) -> None:
        if not self.clients:
            return
        stale: list[Any] = []
        for ws in list(self.clients):
            try:
                await ws.send(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.clients.discard(ws)

    async def _ws_handler(self, websocket: Any) -> None:
        self.clients.add(websocket)
        try:
            async for raw in websocket:
                try:
                    msg = json.loads(raw)
                except (json.JSONDecodeError, ValueError, OverflowError):
                    continue
                validated = validate_command(msg)
                if validated is None:
                    continue
                self.send_command_udp(validated)
                for stream in self.streams:
                    stream.apply_fault(validated["cmd"])
        finally:
            self.clients.discard(websocket)

    async def _replay_loop(self) -> None:
        next_tick = time.monotonic()
        while True:
            packets = [stream.next_packet() for stream in self.streams]
            for pkt in packets:
                await self.broadcast(json.dumps(pkt, separators=(",", ":")))
            next_tick += TICK_SEC
            delay = next_tick - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            else:
                next_tick = time.monotonic()

    async def _udp_loop(self) -> None:
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.udp_host, self.udp_port))
        sock.setblocking(False)
        self.udp_sock = sock
        try:
            while True:
                data = await loop.sock_recv(sock, 65535)
                for line in data.decode("utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                    except (json.JSONDecodeError, ValueError, OverflowError):
                        continue
                    validated = validate_telemetry_packet(parsed)
                    if validated is None:
                        continue
                    await self.broadcast(json.dumps(validated, separators=(",", ":")))
        finally:
            sock.close()

    async def run(self) -> None:
        # The headless collector imports the packet validator without starting the bridge.
        import websockets

        async with websockets.serve(self._ws_handler, self.ws_host, self.ws_port):
            mode = "replay" if self.streams else f"udp:{self.udp_port}"
            print(f"[bridge] mode={mode} ws=ws://{self.ws_host}:{self.ws_port} cmd_udp={','.join(f'{h}:{p}' for h, p in self.cmd_targets)}", flush=True)
            if self.streams:
                await self._replay_loop()
            else:
                await self._udp_loop()


def parse_target(text: str) -> tuple[str, int]:
    host, sep, port = text.rpartition(":")
    if not sep or not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise SystemExit(f"--cmd-also expects HOST:PORT, got {text!r}")
    return host, int(port)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="BreathGuard UDP <-> WebSocket telemetry bridge")
    p.add_argument("--udp-host", default="0.0.0.0")
    p.add_argument("--udp-port", type=int, default=5005)
    p.add_argument("--ws-host", default="127.0.0.1")
    p.add_argument("--ws-port", type=int, default=8765)
    p.add_argument("--cmd-host", default="127.0.0.1")
    p.add_argument("--cmd-port", type=int, default=5006)
    p.add_argument("--cmd-also", action="append", default=[], metavar="HOST:PORT",
                   help="Also send fault commands here (repeatable), e.g. the Linux run on 127.0.0.1:5007")
    p.add_argument("--replay", type=Path, help="Single bg_sim_cli CSV used for both QNX and Linux replay")
    return p


def main() -> None:
    args = build_parser().parse_args()
    streams: list[ReplayStream] = []
    if args.replay:
        streams = [
            ReplayStream(args.replay, "qnx"),
            ReplayStream(args.replay, "linux"),
        ]

    server = BridgeServer(
        udp_host=args.udp_host,
        udp_port=args.udp_port,
        ws_host=args.ws_host,
        ws_port=args.ws_port,
        cmd_host=args.cmd_host,
        cmd_port=args.cmd_port,
        streams=streams,
        extra_cmd_targets=[parse_target(t) for t in args.cmd_also],
    )
    try:
        asyncio.run(server.run())
    except KeyboardInterrupt:
        pass
    finally:
        server.cmd_sock.close()


if __name__ == "__main__":
    main()
