# BreathGuard

**Every breath on time, even when the AI fails.**

BreathGuard is an AI-assisted ventilator controller for a simulated patient, built for **QNX 8.0**. A small neural
network flags patient-ventilator asynchrony. A deterministic real-time core delivers every breath on schedule,
whether or not that network is running.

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
- **Everything else.** `aid` runs on CPU 0 under `SCHED_SPORADIC`, so it gets a fixed share and cannot starve
  the real-time pair. `supervisor` restarts it if it dies or stalls.
- **Why.** Details and the cycle-time budget are in [docs/architecture-review.md](docs/architecture-review.md).

## Results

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

These are not QNX numbers. The x86_64 maximum exceeds the 1 ms inference target, so the QNX measurement is still
owed (T-001). Ventilation does not depend on it, because `aid` is advisory.

### QNX 8.0 vs stock Linux under stress

Same code, same load, one guest at a time on Windows x86-64 QEMU. All stress-test runs are pending the Windows
QNX 8.0 target run (T-001). Each cell in this table is *late or missing valve control commands* out of scheduled 1 ms
cycles from the native split path (`lungd` + `ctrl` + `/dev/lung`), kept distinct from single-process timer wake-ups
below; see [docs/architecture-review.md](docs/architecture-review.md) and [qnx/README.md](qnx/README.md).

| Condition | QNX 8.0 | Stock Linux |
| --- | --- | --- |
| Idle | Pending (T-001) | Pending (T-001) |
| CPU hog on the shared core | Pending (T-001) | Pending (T-001) |
| AI process stalled | Pending (T-001) | Pending (T-001) |
| AI process killed and restarted | Pending (T-001) | Pending (T-001) |

For scale, a 60 s run of the single-process 1 kHz timer loop (`bg_rt_demo`) on macOS, a non-real-time OS, woke
182 of 60,000 ticks at least 1 ms late (max 13.8 ms). See [docs/measurements.md](docs/measurements.md).

### Capture and compare live timing (`bg_live_demo`)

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

**QNX 8.0 cross-compile.** From a shell with the QNX SDP 8.0 environment loaded (`qnxsdp-env.sh` or `.bat`):

```sh
cmake -S . -B build/qnx -G Ninja -DCMAKE_TOOLCHAIN_FILE=qnx/cmake/qnx-x86_64.cmake
cmake --build build/qnx
```

Copy the binaries to a two-vCPU QNX guest and follow [qnx/README.md](qnx/README.md).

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
