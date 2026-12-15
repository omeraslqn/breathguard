# BreathGuard

**Every breath on time, even when the AI fails.**

BreathGuard is an AI-assisted ventilator controller for a simulated patient, built for **QNX 8.0**. A small neural
network flags patient-ventilator asynchrony in a separate, supervised process. The control loop runs at 1 kHz
independently of the detector, and a timed backup rhythm takes over if a valve command is missed.

> This is a simulation for research and demonstration. **It is not a medical device.**

**▶ Demo video (2:12):** https://youtu.be/zLPXC7pgEyU

![BreathGuard Dashboard](docs/dashboard.png)

*Illustrative dashboard replay using simulated Linux timing (not measured benchmark data). [15 s UI interaction clip](docs/dashboard-demo.mp4)*

Status: in development for the [QNX Global Hackathon](https://qnx.devpost.com/), Robotics & Medical category.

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

On Windows 11 x86-64, QNX ran in QEMU inside WSL2 Ubuntu 26.04 (two virtualization layers). Stock Linux ran
directly in WSL2 (one layer). The QNX build used SDP 8.0 Build 141. For the T-001 timer benchmark, guest
`pidin info` reported `CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB` and **2 processors**.

- **Detector recovery in 20.1 ms.** On the QNX 8.0 guest, `test_aid.sh` exited 0 after the fix in `03f31c1`.
  From the detected `SIGKILL` exit of `aid`, the supervisor logged `fault_to_ready_ms=20.143` and
  `fault_to_fresh_ms=20.143`.
  [T-019 guest verification](docs/measurements.md#t-019-guest-verification-2026-12-02-same-desktop)
- **Supervisor fault test.** In `test_supervisor.sh`, replacement workers reported READY at 10.0 ms (exit),
  139.9 ms (stall) and 150.0 ms (exit). The first fresh result arrived at 349.9 ms. All four times start at
  the first detected fault. [T-001 guest results](docs/measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)
- **Breath parity.** `test_boundary_parity` ran `normal-17`, `double_trigger-1` and `delayed_cycling-2` for
  12,000 ticks each. Maximum waveform error was 0 and breath boundaries were identical.

Native `lungd` + `ctrl` per-cycle valve-command timing remains unmeasured.

### Live split-screen dashboard

Click **Kill AI** to simulate an inference pause. The AI status reads `restarting` while the simulated
breathing waveforms continue. [Live capture commands](docs/video-script.md#a-split-screen-dashboard-take)

The `bg_live_demo` rerun (`47870c1`, 2026-12-02 at 14:38) used the same desktop as the timer benchmarks.
QNX used FIFO 60 on guest CPU 1 with priority-5 hogs. Linux used `chrt -f 80` with `SCHED_OTHER` hogs.
QEMU ran the same two-vCPU guest and its host threads were pinned to four WSL2 CPUs (`qnx/wsl/pin_cores.sh`). A stale second instance was stopped.
QNX and Linux counted **8 and 0** wakes at least 1 ms late in 10 s at idle, then **+12 and +26** over 30 s
with CPU hogs (rolling p99 about **0.55–0.85 ms** and **0.1 ms**, respectively). The gap largely disappeared
with both loops at real-time priority. QNX's idle misses point to nested virtualization as a likely major
source of noise. [Live measurements](docs/measurements.md#live-split-screen-dashboard)

### T-001 load comparison

Each `bg_rt_demo` run scheduled 60,000 ticks at 1 kHz over 60 s. An overrun is a timer wake at least 1 ms late.
The RT runs used `chrt -f 80` on Linux and `on -p 60f` on QNX. Linux's 12 normal-priority hogs kept all 12 host
threads busy, allowing Hyper-V to preempt WSL2 vCPUs. Four normal-priority hogs in the two-vCPU QNX guest kept
about two host threads busy. In the disk I/O runs, Linux used `dd` with `oflag=direct` and QNX used `dd`'s default
write mode.

| Scenario | Linux WSL2 max lateness / overruns | QNX 8.0 max lateness / overruns |
| --- | ---: | ---: |
| Idle, RT | 0.43 ms / 0 | 0.64 ms / 0 |
| CPU hogs, RT | 12.62 ms / 1,812 | 0.28 ms / 0 |
| CPU hogs, default priority | 104.2 ms / 1,597 | 15.97 ms / 50,268 |
| 2 hogs + disk I/O, RT | 7.96 ms / 33 | 2.34 ms / 3 |

Linux had lower raw wake lateness at idle, consistent with the earlier idle runs. [Earlier idle measurements](docs/measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)

Under CPU load, Linux recorded 1,812 overruns at FIFO 80, with 8 µs p50 and 2,943 µs p99 wake lateness.
QNX recorded 36 µs at p50 and 102 µs at p99. Under the same QNX CPU load, FIFO 60 held 1 kHz with zero
overruns and default priority recorded 50,268. [T-001 load measurements](docs/measurements.md#t-001-load-comparison-same-desktop-60-s--1-khz-bg_rt_demo-each)

The matched-load Linux CPU-only rerun is pending. [Rerun handoff](handoff/neon.md#t-020b-rerun-linux-with-four-hogs-on-two-cpus)

### T-021 QNX self-placement

In the QNX 8.0 guest verification (`c89b098`), `bg_rt_demo` applied `BG_LUNG_STEP` itself (FIFO 60, CPU 1,
runmask `0x2`). Each run scheduled 60,000 ticks at 1 kHz. The `--no-rt` run inherited default priority and
kept the same four hogs running. [T-021 guest verification](docs/measurements.md#t-021-guest-verification-2026-12-02-same-desktop)

| Scenario | p50 / p99 wake lateness | Max wake lateness | Overruns / 60,000 ticks |
| --- | ---: | ---: | ---: |
| Idle, RT | 170 / 216 µs | 0.38 ms | 0 |
| 4 CPU hogs, RT | 39 / 103 µs | 0.77 ms | 0 |
| 4 CPU hogs, `--no-rt` | 3,944 / 7,954 µs | 15.96 ms | 50,257 |
| 2 hogs + disk I/O, RT | 39 / 95 µs | 0.24 ms | 0 |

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

The x86_64 VM maximum exceeded the 1 ms inference target. Standalone QNX `aid` inference latency and full worker-job
timing remain unmeasured. The detector runs outside the valve control path.

### Capture dashboard faults and timer wakes (`bg_live_demo`)

For a live split screen, run both demos and point their telemetry at UDP port 5005 on the recorder. Set `qnx_ip`
and `linux_ip` to the reachable addresses of the demos. The bridge sends each fault command to both endpoints.
The dashboard's **Kill AI** action simulates an inference pause. Use the native supervisor procedure to capture
an `aid` process kill. [Recording procedure](docs/video-script.md#capture-commands)

```sh
uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
  --udp-port 5005 --cmd-host "$qnx_ip" --cmd-port 5006 --cmd-also "$linux_ip:5007"
```

For headless plots, stop the dashboard bridge and run the collector and demos one at a time with the same seed,
run length and fault schedule. Start each collector before its demo and keep the demo running until it receives
the final `clear` command. [Headless capture commands](docs/video-script.md#b-headless-telemetry-and-plot)

```sh
uv run python scripts/capture_telemetry.py --duration 15 --out qnx.jsonl --summary qnx.json \
  --fault cpu_hog --fault-host "$qnx_ip" --fault-port 5006 --fault-at 5
uv run python scripts/capture_telemetry.py --duration 15 --out linux.jsonl --summary linux.json \
  --fault cpu_hog --fault-host "$linux_ip" --fault-port 5007 --fault-at 5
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

Follow the QNX run guide to set up WSL2 and stage the binaries. Check telemetry and command reachability before
recording the live split screen. [QNX run guide](qnx/README.md) · [Live capture commands](docs/video-script.md#a-split-screen-dashboard-take)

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
