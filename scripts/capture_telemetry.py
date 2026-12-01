#!/usr/bin/env python3
"""Capture a live BreathGuard run and summarize the timing fields Telemetry v1 reports."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import signal
import socket
from statistics import median
import sys
import time
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard.bridge import VALID_CMDS, validate_telemetry_packet


def live_packet(line: str) -> dict[str, Any] | None:
    """Parse one line from bg_live_demo, accepting only valid live telemetry."""
    try:
        packet = validate_telemetry_packet(json.loads(line, parse_constant=reject_constant))
    except (ValueError, RecursionError):
        return None
    return packet if packet is not None and packet.get("mode") == "live" else None


def reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant {value}")


def summarize(packets: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize one run's rolling p99 reports and positive AI timing reports."""
    ordered = sorted(packets, key=lambda packet: packet["t"])
    lateness = sorted(packet["lateness_us_p99"] for packet in ordered)
    ai = [packet["ai"]["inference_us"] for packet in ordered if packet["ai"]["inference_us"] > 0]
    return {
        "packet_count": len(ordered),
        "sample_count": sum(len(packet["p_aw"]) for packet in ordered),
        "p50_us": median(lateness) if lateness else None,
        "p99_us": lateness[(99 * len(lateness) + 99) // 100 - 1] if lateness else None,
        "max_us": lateness[-1] if lateness else None,
        "total_deadline_misses": ordered[-1]["deadline_misses"] if ordered else None,
        "ai_inference_p50_us": median(ai) if ai else None,
        "ai_inference_max_us": max(ai) if ai else None,
        "events": [{"t": packet["t"], "event": event}
                   for packet in ordered for event in packet["events"]],
    }


def capture(args: argparse.Namespace) -> list[dict[str, Any]]:
    packets = []
    fault_address = (socket.gethostbyname(args.fault_host), args.fault_port) if args.fault else None
    fault_sent = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((args.host, args.port))
        with args.out.open("w", encoding="utf-8", buffering=1) as out:
            duration = args.duration or math.inf
            end = time.monotonic() + duration
            fault_time = math.inf
            try:
                print(f"Listening on {args.host}:{sock.getsockname()[1]}", flush=True)
                while (now := time.monotonic()) < end:
                    if fault_address is not None and now >= fault_time:
                        fault_sent = True
                        fault_time = math.inf
                        send_fault(sock, fault_address, args.fault)
                    wake = min(end, fault_time)
                    timeout = max(1e-6, wake - time.monotonic()) if math.isfinite(wake) else None
                    sock.settimeout(timeout)
                    try:
                        datagram = sock.recv(65535).decode("utf-8")
                    except (TimeoutError, UnicodeDecodeError):
                        continue
                    for line in datagram.split("\n"):
                        packet = live_packet(line)
                        if packet is None:
                            continue
                        if packets and packet["src"] != packets[0]["src"]:
                            raise ValueError("Received both QNX and Linux packets. Capture each on a separate port.")
                        if not packets:
                            started = time.monotonic()
                            end = started + duration
                            if fault_address is not None:
                                fault_time = started + args.fault_at
                        out.write(line.strip() + "\n")
                        packets.append(packet)
            except KeyboardInterrupt:
                pass
            finally:
                if fault_address is not None and fault_sent:
                    send_fault(sock, fault_address, "clear")
    return packets


def send_fault(sock: socket.socket, address: tuple[str, int], command: str) -> None:
    sock.sendto((json.dumps({"cmd": command}) + "\n").encode("utf-8"), address)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="IPv4 listen address (default: all interfaces)")
    parser.add_argument("--port", type=int, default=5005, help="listen port (default: 5005)")
    parser.add_argument("--duration", type=float, default=15.0,
                        help="seconds to record or wait for the stream to start (default: 15, 0: until stopped)")
    parser.add_argument("--out", type=Path, required=True, help="raw telemetry JSONL path")
    parser.add_argument("--summary", type=Path, required=True, help="summary JSON path")
    parser.add_argument("--fault", choices=sorted(VALID_CMDS - {"clear"}), help="fault command to send once")
    parser.add_argument("--fault-host", default="127.0.0.1", help="demo host for fault commands (default: 127.0.0.1)")
    parser.add_argument("--fault-port", type=int, default=5006, help="demo fault port (default: 5006)")
    parser.add_argument("--fault-at", type=float, default=5.0, help="seconds from first live packet to fault (default: 5)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535 or not 1 <= args.fault_port <= 65535:
        parser.error("listen and fault ports must be valid UDP ports (only the listen port can be zero)")
    if not all(math.isfinite(seconds) and seconds >= 0 for seconds in (args.duration, args.fault_at)):
        parser.error("--duration and --fault-at must be finite, nonnegative seconds")
    if args.fault and args.duration and args.fault_at >= args.duration:
        parser.error("--fault-at must be less than --duration when scheduling a fault")
    if args.out.resolve() == args.summary.resolve():
        parser.error("--out and --summary must be different paths")

    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        packets = capture(args)
        if not packets:
            parser.exit(1, f"{parser.prog}: no live telemetry received\n")
        args.summary.write_text(json.dumps(summarize(packets), separators=(",", ":")) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
