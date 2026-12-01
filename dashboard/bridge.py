"""BreathGuard UDP <-> WebSocket bridge and deterministic CSV replay server.

Telemetry v1 (UDP port 5005, 20 ms packets, 20 samples @ 1 kHz):
{
  "src": "qnx" | "linux",
  "t": float,
  "p_aw": [float x 20],
  "flow": [float x 20],
  "vol": [float x 20],
  "phase": [int x 20],
  "lateness_us_p99": int,
  "deadline_misses": int,
  "ai": {"label": str, "conf": float, "inference_us": int, "status": str},
  "events": [str]
}
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
from pathlib import Path
import socket
import time
from typing import Any

import websockets

BATCH_SAMPLES = 20
TICK_SEC = 0.020


class ReplayStream:
    """Streams bg_sim_cli CSV rows in 20-sample (20 ms) Telemetry v1 packets."""

    def __init__(self, csv_path: Path, src: str, linux_fault_after: float = 1.5) -> None:
        self.src = src
        self.linux_fault_after = linux_fault_after
        self.rows = self._load_csv(csv_path)
        self.idx = 0
        self.elapsed = 0.0
        self.deadline_misses = 0
        self.last_phase = 0
        self.breath_start_t = 0.0
        self.breath_count = 0
        self.ai_label = "normal"
        self.ai_conf = 0.96
        self.ai_inference_us = 228
        self.ai_restarting_until = 0.0
        self.fault_active = {"cpu_hog": False, "mem_pressure": False}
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

    def apply_fault(self, cmd: str) -> None:
        if cmd == "clear":
            self.fault_active["cpu_hog"] = False
            self.fault_active["mem_pressure"] = False
            if self.src == "linux":
                self.deadline_misses = 0
            self.pending_events.append(f"{self.src}: faults cleared")
        elif cmd == "kill_ai":
            if self.src == "qnx":
                self.ai_restarting_until = self.elapsed + 0.35
                self.pending_events.append("supervisor: aid killed -> restarted in 11.4 ms (0 missed breaths)")
            else:
                self.pending_events.append("linux: aid killed -> manual recovery stalled")
        elif cmd in self.fault_active:
            self.fault_active[cmd] = True
            self.pending_events.append(f"{self.src}: fault injected ({cmd})")

    def _update_ai_on_breath(self, t: float, pmus_peak: float, breath_ti: float) -> None:
        self.breath_count += 1
        if breath_ti < 0.72:
            self.ai_label, self.ai_conf = "double_trigger", 0.93
        elif breath_ti > 1.25:
            self.ai_label, self.ai_conf = "delayed_cycling", 0.94
        elif pmus_peak > 7.5:
            self.ai_label, self.ai_conf = "premature_cycling", 0.91
        elif self.breath_count % 5 == 4:
            self.ai_label, self.ai_conf = "ineffective_effort", 0.92
        else:
            self.ai_label, self.ai_conf = "normal", 0.97

    def next_packet(self) -> dict[str, Any]:
        p_aw: list[float] = []
        flow: list[float] = []
        vol: list[float] = []
        phase: list[int] = []
        pmus_peak = 0.0
        last_t = 0.0

        for _ in range(BATCH_SAMPLES):
            t_raw, p, fl, v, pmus, ph = self.rows[self.idx]
            self.idx = (self.idx + 1) % len(self.rows)
            if ph == 1 and self.last_phase == 0:
                breath_ti = max(0.2, t_raw - self.breath_start_t)
                if self.elapsed > 0.5:
                    self._update_ai_on_breath(t_raw, pmus_peak, breath_ti)
                self.breath_start_t = t_raw
                pmus_peak = 0.0
            pmus_peak = max(pmus_peak, pmus)
            self.last_phase = ph
            last_t = self.elapsed
            p_aw.append(round(p, 4))
            flow.append(round(fl, 4))
            vol.append(round(v, 4))
            phase.append(ph)

        self.elapsed += TICK_SEC
        step_idx = int(round(self.elapsed / TICK_SEC))

        if self.src == "qnx":
            lateness_us_p99 = 18 + (step_idx % 5)
            ai_status = "restarting" if self.elapsed < self.ai_restarting_until else "online"
            ai_us = 225 + (step_idx % 4) * 12
        else:
            stressed = (
                self.elapsed >= self.linux_fault_after
                or self.fault_active["cpu_hog"]
                or self.fault_active["mem_pressure"]
            )
            ai_status = "online"
            ai_us = 260 + (step_idx % 7) * 28
            if stressed:
                wave = 0.5 + 0.5 * math.sin(self.elapsed * 2.3)
                burst = 2 if (step_idx % 7 == 0) else 1
                self.deadline_misses += burst
                lateness_us_p99 = int(1850 + wave * 11800)
                if step_idx % 25 == 0:
                    self.pending_events.append(
                        f"linux: DEADLINE MISS #{self.deadline_misses} (p99 {lateness_us_p99} us)"
                    )
            else:
                lateness_us_p99 = 240 + (step_idx % 9) * 14

        events = self.pending_events[-4:]
        self.pending_events.clear()
        return {
            "src": self.src,
            "t": round(last_t, 3),
            "p_aw": p_aw,
            "flow": flow,
            "vol": vol,
            "phase": phase,
            "lateness_us_p99": lateness_us_p99,
            "deadline_misses": self.deadline_misses,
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
    ) -> None:
        self.udp_host = udp_host
        self.udp_port = udp_port
        self.ws_host = ws_host
        self.ws_port = ws_port
        self.cmd_host = cmd_host
        self.cmd_port = cmd_port
        self.streams = streams or []
        self.clients: set[Any] = set()
        self.cmd_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_sock: socket.socket | None = None

    def send_command_udp(self, payload: dict[str, Any]) -> None:
        line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        self.cmd_sock.sendto(line, (self.cmd_host, self.cmd_port))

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
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and "cmd" in msg:
                    self.send_command_udp(msg)
                    cmd = str(msg["cmd"])
                    for stream in self.streams:
                        stream.apply_fault(cmd)
        finally:
            self.clients.discard(websocket)

    async def _replay_loop(self) -> None:
        next_tick = time.monotonic()
        while True:
            for stream in self.streams:
                pkt = stream.next_packet()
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
                        json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    await self.broadcast(line)
        finally:
            sock.close()

    async def run(self) -> None:
        async with websockets.serve(self._ws_handler, self.ws_host, self.ws_port):
            mode = "replay" if self.streams else f"udp:{self.udp_port}"
            print(f"[bridge] mode={mode} ws=ws://{self.ws_host}:{self.ws_port} cmd_udp={self.cmd_host}:{self.cmd_port}", flush=True)
            if self.streams:
                await self._replay_loop()
            else:
                await self._udp_loop()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="BreathGuard UDP <-> WebSocket telemetry bridge")
    p.add_argument("--udp-host", default="0.0.0.0")
    p.add_argument("--udp-port", type=int, default=5005)
    p.add_argument("--ws-host", default="127.0.0.1")
    p.add_argument("--ws-port", type=int, default=8765)
    p.add_argument("--cmd-host", default="127.0.0.1")
    p.add_argument("--cmd-port", type=int, default=5006)
    p.add_argument("--replay", type=Path, help="Single bg_sim_cli CSV used for both QNX and Linux replay")
    p.add_argument("--replay-qnx", type=Path, help="bg_sim_cli CSV for QNX column")
    p.add_argument("--replay-linux", type=Path, help="bg_sim_cli CSV for Linux column")
    p.add_argument("--linux-fault-after", type=float, default=1.5, help="Seconds before replay injects Linux misses")
    return p


def main() -> None:
    args = build_parser().parse_args()
    streams: list[ReplayStream] = []
    if args.replay_qnx or args.replay_linux:
        qnx_csv = args.replay_qnx or args.replay_linux
        linux_csv = args.replay_linux or args.replay_qnx
        assert qnx_csv is not None and linux_csv is not None
        streams = [
            ReplayStream(qnx_csv, "qnx", args.linux_fault_after),
            ReplayStream(linux_csv, "linux", args.linux_fault_after),
        ]
    elif args.replay:
        streams = [
            ReplayStream(args.replay, "qnx", args.linux_fault_after),
            ReplayStream(args.replay, "linux", args.linux_fault_after),
        ]

    server = BridgeServer(
        udp_host=args.udp_host,
        udp_port=args.udp_port,
        ws_host=args.ws_host,
        ws_port=args.ws_port,
        cmd_host=args.cmd_host,
        cmd_port=args.cmd_port,
        streams=streams,
    )
    try:
        asyncio.run(server.run())
    except KeyboardInterrupt:
        pass
    finally:
        server.cmd_sock.close()


if __name__ == "__main__":
    main()
