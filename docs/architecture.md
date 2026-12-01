# BreathGuard architecture (v0, 2026-12-01)

Status: draft v0.1. Updated by D-007 because QNX 8.0 has no APS. Astra reviews it in T-003 before any QNX-specific C code is written.

## One-line claim

Under any load or AI failure, every breath is delivered on time. Linux running the same code cannot promise that.

## Processes on the QNX target

```
                    ┌──────────────── RT core (pinned, FIFO high) ─────────────────┐
                    │                                                           │
  chaos (fault  ──► │  lungd  ◄── 1 kHz ──►  ctrl  ──► supervisor (heartbeats)  │
  injector,         │  /dev/lung            (ventilator     │ restarts aid,     │
  low priority)     │  patient model         loop)          │ safe mode         │
                    └──────────────────────────┬────────────┴───────────────────┘
                                               │ waveform windows
                    ┌──── AI (FIFO mid, sporadic) ─▼───────┐     ┌── Low prio ──┐
                    │  aid: int8 asynchrony detector   │ ──► │ telemetryd ──UDP──┼──► host dashboard
                    └──────────────────────────────────┘     └───────────────────┘
```

| Process | Job | Timing | QNX feature showcased |
| --- | --- | --- | --- |
| `lungd` | Single-compartment patient lung: `P_aw = V/C + R·Q + PEEP − P_mus(t)`. Exposed as `/dev/lung` (read state, write the valve command). | Steps at 1 kHz on its own timer. The physical "patient" never waits. | Resource manager |
| `ctrl` | Pressure-control ventilation: flow trigger, inspiratory pressure, flow-based cycling to expiration | 1 kHz period, ≤ 200 µs of work per cycle | High-resolution timer (`TIMER_TOLERANCE`), FIFO priority, runmask pinning |
| `aid` | Student model (int8, < 100 KB) classifies the last breath: normal / ineffective effort / double trigger / premature cycling / delayed cycling | Once per breath, ≤ 1 ms | Lower priority on other cores plus optional `SCHED_SPORADIC`, so it cannot starve `ctrl` |
| `supervisor` | Heartbeat watchdog for `ctrl` and `aid`. Restarts `aid` on a crash. If `ctrl` misses N deadlines, puts the patient into safe backup ventilation. | Every 10 ms | Process supervision, message passing, pulses |
| `telemetryd` | Ring buffer of waveforms, deadline stats and AI events, sent to the host over UDP | 50 Hz | Runs at the lowest priority |
| `chaos` | Fault injection on command: CPU hog, kill `aid`, memory pressure, network flood | On demand | Demonstrates isolation |

## Host side

- **Dashboard** (Claude Sonnet builds the UI):
  - live pressure, flow and volume waveforms, breath markers and AI alerts
  - fault buttons that send commands to `chaos`
  - a big **deadline misses: 0** counter
- **Linux twin:** the same `lungd`, `ctrl` and `aid` sources, built for stock Linux with POSIX timers, are run
  under the same `chaos` load. It is shown side by side in the video.

## ML pipeline (Colab)

1. `sim/` generates about 1M breaths, randomized over patient phenotype (R, C, effort strength and timing) and
   ventilator settings, with labelled asynchrony types.
2. Teacher: a 1D CNN or small transformer on pressure and flow windows, trained on an A100.
3. Student: a tiny 1D CNN distilled from the teacher, int8-quantized, exported as C arrays plus a fixed-point
   inference routine.
4. The student is verified for accuracy against the teacher, and for worst-case execution time on QNX.

## Measured claims (each needs a script and a plot)

- Distribution of `ctrl` cycle jitter on QNX vs Linux, idle and under `chaos`
- Deadline misses per 10,000 cycles: QNX vs Linux
- Time for `aid` to restart after a kill. Over the same window, `ctrl` misses 0 deadlines.
- Student vs teacher accuracy, and the student's inference time per breath
