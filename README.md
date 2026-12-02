# BreathGuard

**Every breath on time, even when the AI fails.**

BreathGuard is an AI-assisted ventilator controller for a simulated patient, built for **QNX 8.0**. A small neural
network flags patient-ventilator asynchrony in a separate, supervised process. The control loop runs at 1 kHz
independently of the detector, and a timed backup rhythm takes over if a valve command is missed.

> This is a simulation for research and demonstration. **It is not a medical device.**

![BreathGuard Dashboard](docs/dashboard.png)

*Illustrative dashboard replay using simulated Linux timing (not measured benchmark data). [15 s UI interaction clip](docs/dashboard-demo.mp4)*

Status: in development for the [QNX Global Hackathon](https://qnx.devpost.com/), Robotics & Medical category.
Numbers below are measured, and cells that still need a measurement say so.

## Architecture

The simulated lung owns the only 1 kHz clock. At each tick `lungd` publishes a sample, `ctrl` answers with the command
for the next tick, and nothing in that loop waits for the AI. If a command is late or missing, `lungd` latches a timed
backup rhythm.

```mermaid
flowchart LR
    subgraph CPU1["CPU 1: real-time"]
        lungd["lungd, prio 60"]
        ctrl["ctrl, prio 59"]
        lungd -->|"sample k: shm + pulse"| ctrl
        ctrl -->|"command k+1: shm"| lungd
    end
    subgraph CPU0["CPU 0: everything else"]
        lung["/dev/lung resmgr"]
        aid["aid, SCHED_SPORADIC"]
        sup["supervisor"]
        tel["telemetryd"]
    end
    lungd --> lung
    sup -.->|"restarts"| aid
    aid -.->|"advisory result"| tel
    lungd --> tel
    tel -->|"UDP 5005"| bridge["dashboard/bridge.py"]
    bridge -->|"WebSocket"| ui["React UI"]
```

- **Real-time pair.** `lungd` and `ctrl` run on CPU 1 and exchange fixed single-producer/single-consumer slots in
  shared memory, with one pulse as the wake-up. Only these two can apply a valve command.
- **Advisory worker.** `aid` runs on CPU 0 under `SCHED_SPORADIC`, which caps its time at elevated priority.
  `supervisor` restarts it if it dies or stalls.
- **Why.** Details and the cycle-time budget are in [docs/architecture-review.md](docs/architecture-review.md).

## Results

### QNX 8.0 target evidence

On Windows 11 x86-64, QNX ran in QEMU inside WSL2 Ubuntu 26.04 (two virtualization layers). Linux ran directly
in WSL2 (one layer). The QNX build used SDP 8.0 Build 141. Guest `pidin info` reported
`CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB` and **2 processors**.

- **Breath parity.** `test_boundary_parity` ran `normal-17`, `double_trigger-1` and `delayed_cycling-2` for
  12,000 ticks each. Maximum waveform error was 0 and breath boundaries were identical.
- **Supervisor recovery.** In the fault test, replacement workers reported READY at 10.0 ms (exit),
  139.9 ms (~140 ms, stall) and 150.0 ms (exit). The first fresh result arrived at 349.9 ms (~350 ms).
  All four timestamps start at the first detected fault in the sequence.

The idle `bg_rt_demo` runs scheduled 60,000 ticks at 1 kHz over 60 s. An overrun is a timer wake at least 1 ms late.

| Platform and run | p50 | p99 | Max | Overruns |
| --- | ---: | ---: | ---: | ---: |
| QNX 8.0 in QEMU, run 1 | 145 µs | 249 µs | 1.61 ms | 1 |
| QNX 8.0 in QEMU, run 2 | 180 µs | 248 µs | 0.50 ms | 0 |
| Linux WSL2, `chrt -f 80` | 130 µs | 141 µs | 0.22 ms | 0 |

RT-prioritized Linux recorded lower idle wake lateness. At 1 kHz under two virtualization layers, QNX recorded
1 of 60,000 wakes at least 1 ms late in run 1 and 0 of 60,000 in run 2. The supervisor test measures recovery of a
separate worker. The timer benchmark measures wake lateness. Native valve-command deadlines during faults, the
loaded QNX/Linux comparison and guest networking are pending. [T-001 measurements](docs/measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)

### Distilled int8 student model

A 288,997-parameter teacher is distilled into an 8,373-parameter student, quantized to int8, and run in C.
Metrics come from [`colab/export/metrics.json`](colab/export/metrics.json) on a held-out test split of 5,000 windows.

| Model | Macro-F1 | Size |
| --- | ---: | ---: |
| Float teacher | 0.9715 | 288,997 parameters |
| Float student | 0.9125 | 8,373 parameters |
| **int8 student (shipped)** | **0.9108** | **9,272 B** |

Float and int8 agree on the winning class for **98.12%** of test windows. The C implementation matches the Python
integer reference bit for bit on 32 parity vectors.

> [!NOTE]
> Per [D-010](docs/decisions.md), the student was trained on the 50k-breath Colab T4 smoke dataset. The planned
> 1M-breath A100 run was skipped, and the acceptance gate was set to at least 98.0% agreement and 0.90 int8 F1.

### Inference latency

One `bg_nn_classify` call (`bg_nn_bench`) on 32 prequantized fixture windows, 10,000 calls per run, default scheduler,
no real-time priority (classification only, excluding input quantization). See
[docs/measurements.md](docs/measurements.md) for method and reproduction.

| Platform | Compiler | Median | Observed max |
| --- | --- | ---: | ---: |
| macOS 27.2.1, arm64 (initial) | Apple Clang 21.0.0, `-O2` | 25,000 ns | 758,166 ns |
| macOS 27.2.1, arm64 (verify) | Apple Clang 21.0.0, `-O2 -Wpedantic` | 24,917 ns | 145,833 ns |
| Ubuntu 24.04, x86_64 (Colab CPU VM) | GCC 13.3.0, `-O2 -Wpedantic` | 442,482 ns | 2,766,502 ns |

The x86_64 VM maximum exceeded the 1 ms inference target. Full AI job timing on QNX is pending. The detector
runs outside the valve control path.

### Capture and compare live timing (`bg_live_demo`)

This capture requires a reachable QNX guest. End-to-end guest networking was pending in T-001.

`bg_live_demo` streams live Telemetry v1 packets and counts **timer wake-ups ≥ 1 ms late** on its 1 kHz loop (and its
dashboard `kill_ai` command simulates an in-process inference pause, `ai_paused_sim`; real worker `SIGKILL` recovery
uses `supervisor` + `aid` in [qnx/README.md](qnx/README.md)). Start the collector on the recording host, then start
`bg_live_demo` on QNX with `--src qnx --host <recorder-ip> --port 5005 --fault-bind 0.0.0.0`. Keep the demo running
until the collector exits so it can receive the final `clear` command. Repeat on stock Linux with `--src linux --fault-bind 0.0.0.0`,
using the same seed, run length and fault schedule. Set `qnx_ip` and `linux_ip` on the recording
host to the respective demo hosts' IPv4 addresses.

```sh
uv run python scripts/capture_telemetry.py --duration 15 --out qnx.jsonl --summary qnx.json \
  --fault cpu_hog --fault-host "$qnx_ip" --fault-port 5006 --fault-at 5
uv run python scripts/capture_telemetry.py --duration 15 --out linux.jsonl --summary linux.json \
  --fault cpu_hog --fault-host "$linux_ip" --fault-port 5006 --fault-at 5
uv run --with matplotlib python scripts/plot_comparison.py --qnx qnx.jsonl --linux linux.jsonl \
  --out comparison.png
```

Capture and fault timers start with the first live packet. The plot uses each demo's sample clock
and marks the first fault confirmation at the timestamp of the packet that reported it.
Telemetry v1 reports one rolling p99 lateness value per packet, over up to 10 seconds of
samples. The summary's p50, nearest-rank p99 and max describe those packet values.
`total_deadline_misses` comes from the last captured packet in demo time and covers the run up
to that point. AI percentiles use positive packet reports, which may repeat the latest inference.

## Quick start

Requires CMake 3.16+, a C11 compiler, and [uv](https://docs.astral.sh/uv/) for Python.

**Build and test on the host (macOS or Linux).** Out-of-tree, with `-Wall -Wextra -Wpedantic -Werror`:

```sh
build_dir=$(mktemp -d)
cmake -S . -B "$build_dir"
cmake --build "$build_dir"
ctest --test-dir "$build_dir" --output-on-failure
```

**Python tests** (simulator parity, dataset, export, dashboard bridge, telemetry capture and plotting):

```sh
uv run --with-requirements requirements.txt --with-requirements dashboard/requirements.txt --with pytest pytest tests
```

**Dashboard replay.** Replays a simulated patient in the browser at <http://127.0.0.1:5173>. Needs Node.js.

```sh
make dashboard-replay
```

**QNX 8.0 cross-compile.** On WSL2 Ubuntu with the QNX SDP 8.0 environment loaded:

```sh
cmake -S . -B build-qnx -DCMAKE_TOOLCHAIN_FILE=qnx/cmake/qnx-x86_64.cmake
cmake --build build-qnx
```

Follow the QNX run guide to set up WSL2 and stage the binaries in a two-vCPU guest without networking. [QNX run guide](qnx/README.md)

## Repository map

| Path | Contents |
| --- | --- |
| `core/` | Portable C11 lung model, controller, int8 network and shared-memory exchange |
| `qnx/` | QNX 8.0 processes (`lungd`, `ctrl`, `supervisor`), toolchain file and target notes |
| `sim/` | Python reference lung and ventilator simulator |
| `colab/` | Dataset generation, training and int8 export |
| `dashboard/` | UDP-to-WebSocket bridge and React UI |
| `scripts/` | Headless UDP telemetry capture and QNX-vs-Linux comparison plotter |
| `tests/` | C and Python tests, including parity against the reference simulator |
| `docs/` | Architecture, decisions, measurements and judging map |
| `AGENTS.md`, `handoff/` | Team protocol and task inboxes |

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
