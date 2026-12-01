#!/usr/bin/env python3
"""Render a 1920×1080 comparison from two live BreathGuard telemetry captures."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator, NullLocator, PercentFormatter, StrMethodFormatter

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.capture_telemetry import live_packet

BACKGROUND = "#0B0B0F"
SURFACE = "#16161C"
TEXT = "#F2F2F7"
MUTED = "#ABABB6"
AXIS = "#42424C"
BLUE = "#0A84FF"
RED = "#FF453A"
DEADLINE_US = 1000
FAULT_EVENTS = {
    "cpu_hog_started": "CPU hog",
    "mem_pressure_started": "Memory pressure",
    "ai_killed": "AI interruption",
    "ai_paused_sim": "AI pause (sim)",
}


def load_capture(path: Path, source: str) -> list[dict[str, Any]]:
    packets = []
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            packet = live_packet(line)
            if packet is None or packet["src"] != source:
                raise ValueError(f"{path}:{number}: expected a live {source} telemetry packet")
            packets.append(packet)
    if not packets:
        raise ValueError(f"{path}: no live telemetry packets")
    return sorted(packets, key=lambda packet: packet["t"])


def first_fault(packets: list[dict[str, Any]]) -> tuple[float, str] | None:
    return next(((packet["t"], FAULT_EVENTS[event]) for packet in packets
                 for event in packet["events"] if event in FAULT_EVENTS), None)


def style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor(SURFACE)
    for name, spine in ax.spines.items():
        spine.set_visible(name in ("left", "bottom"))
        spine.set_color(AXIS)
    ax.tick_params(which="both", length=0, pad=8)
    for tick_label in ax.get_xticklabels() + ax.get_yticklabels():
        tick_label.set_fontfamily("DejaVu Sans Mono")


def threshold_scale(ax: plt.Axes, axis: str) -> None:
    # A linear section keeps zero visible while the log section shows long stalls.
    if axis == "x":
        ax.set_xscale("symlog", linthresh=10)
        number_axis = ax.xaxis
    else:
        ax.set_yscale("symlog", linthresh=10)
        number_axis = ax.yaxis
    number_axis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    number_axis.set_minor_locator(NullLocator())


def render(qnx: list[dict[str, Any]], linux: list[dict[str, Any]], title: str, out: Path) -> None:
    fig = plt.figure(figsize=(16, 9), dpi=120)
    fig.patch.set_facecolor(BACKGROUND)
    panels = fig.add_gridspec(1, 2, left=0.075, right=0.965, bottom=0.14, top=0.73, wspace=0.25)
    distribution = fig.add_subplot(panels[0])
    timeline = panels[1].subgridspec(2, 1, height_ratios=(3, 2), hspace=0.30)
    lateness = fig.add_subplot(timeline[0])
    misses = fig.add_subplot(timeline[1], sharex=lateness)

    maximum = max(DEADLINE_US, max(p["lateness_us_p99"] for p in qnx), max(p["lateness_us_p99"] for p in linux))
    distribution.set(xlim=(0, maximum * 1.6), ylim=(0, 103),
                     xlabel="Rolling p99 lateness (µs)", ylabel="Packets at or below")
    distribution.yaxis.set_major_locator(MaxNLocator(5))
    distribution.yaxis.set_major_formatter(PercentFormatter(100, decimals=0))
    threshold_scale(distribution, "x")
    distribution.axvline(DEADLINE_US, color=MUTED, linestyle="--", linewidth=0.9)
    distribution.annotate("1,000 µs deadline", (DEADLINE_US, 0.62), xycoords=("data", "axes fraction"),
                          xytext=(-8, 0), textcoords="offset points", ha="right", color=MUTED,
                          bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 2})
    lateness.set(ylim=(0, maximum * 1.6), ylabel="Rolling p99 (µs)")
    threshold_scale(lateness, "y")
    lateness.axhline(DEADLINE_US, color=MUTED, linestyle="--", linewidth=0.9)
    lateness.tick_params(labelbottom=False)
    misses.set(xlim=(0, max(qnx[-1]["t"], linux[-1]["t"], 0.02)),
               xlabel="Time since demo start (s)", ylabel="Cumulative misses")
    misses.xaxis.set_major_locator(MaxNLocator(6))
    misses.yaxis.set_major_locator(MaxNLocator(4, integer=True))
    max_misses = max(1, qnx[-1]["deadline_misses"], linux[-1]["deadline_misses"])
    misses.set_ylim(-0.04 * max_misses, 1.04 * max_misses)

    fault_labels = []
    for label, packets, color in (("QNX", qnx, BLUE), ("Stock Linux", linux, RED)):
        values = sorted(packet["lateness_us_p99"] for packet in packets)
        percentages = [100 * i / len(values) for i in range(1, len(values) + 1)]
        distribution.step([values[0], *values, maximum * 1.6], [0, *percentages, 100], where="post", color=color)
        times = [packet["t"] for packet in packets]
        marker = "." if len(times) == 1 else None
        lateness.plot(times, [packet["lateness_us_p99"] for packet in packets], color=color, marker=marker)
        misses.step(times, [packet["deadline_misses"] for packet in packets], where="post", color=color, marker=marker)
        fault = first_fault(packets)
        if fault is not None:
            onset, name = fault
            for ax in (lateness, misses):
                ax.axvline(onset, color=color, linestyle=":", linewidth=0.9)
            fault_labels.append(f"{label} {name.lower()} at {onset:.2f} s")

    for ax in (distribution, lateness, misses):
        style_axes(ax)

    fig.text(0.075, 0.94, title, fontsize=28, fontweight="bold", va="top")
    fig.text(0.075, 0.867, "Live telemetry · 1 kHz control loop", color=MUTED)
    fig.text(0.875, 0.867, "QNX", color=BLUE, fontweight="bold", ha="right")
    fig.text(0.965, 0.867, "Stock Linux", color=RED, fontweight="bold", ha="right")
    left, right = distribution.get_position().x0, lateness.get_position().x0
    fig.text(left, 0.788, "Lateness distribution", fontsize=16, fontweight="bold")
    fig.text(left, 0.757, "One rolling p99 value per packet", color=MUTED)
    fig.text(right, 0.788, "Lateness and misses over time", fontsize=16, fontweight="bold")
    fig.text(right, 0.757, " · ".join(fault_labels) or "No fault onset reported", color=MUTED)
    fig.savefig(out, format="png")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qnx", type=Path, required=True, help="live QNX telemetry JSONL path")
    parser.add_argument("--linux", type=Path, required=True, help="live Linux telemetry JSONL path")
    parser.add_argument("--title", default="Control-loop timing on QNX and Linux")
    parser.add_argument("--out", type=Path, default=Path("comparison.png"), help="PNG path (default: comparison.png)")
    args = parser.parse_args()
    if args.out.resolve() in (args.qnx.resolve(), args.linux.resolve()):
        parser.error("--out must be different from both captures")
    try:
        qnx = load_capture(args.qnx, "qnx")
        linux = load_capture(args.linux, "linux")
        with plt.rc_context({
            "font.family": "sans-serif", "font.sans-serif": ["Inter", "Helvetica Neue", "Segoe UI", "DejaVu Sans"],
            "font.size": 12, "text.color": TEXT,
            "axes.labelcolor": TEXT, "axes.labelsize": 12, "axes.grid": False,
            "xtick.color": MUTED, "ytick.color": MUTED, "lines.linewidth": 0.9,
            "savefig.bbox": None, "savefig.dpi": "figure", "savefig.transparent": False,
        }):
            render(qnx, linux, args.title, args.out)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
