# Timing measurements

## T-005 baseline (macOS, not real-time)

One 60 s run of `bg_rt_demo` on macOS 27.2.1 (26B131), arm64, using Apple clang 21.0.0 and CMake 4.5.1. The process used the default scheduler with ordinary background activity and no injected stress. It ran the default patient and controller with a fixed effort every 3 s.

| Period | Scheduled ticks | p50 lateness | p99 lateness | Max lateness | Overruns |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 ms | 60,000 | 208,458 ns | 286,416 ns | 13,764,083 ns | 182 |

Lateness is the elapsed time from a tick's absolute deadline to its measured wake-up, immediately before the simulation step. The timer serves every tick in order. Each tick at least 1 ms late counts once, including ticks served while catching up. Percentiles use nearest ranks across all 60,000 wake-ups. These figures describe wake-up timing on this Mac. Control-step execution time and QNX/Linux timing require separate measurements.

To reproduce from the repository root, use an out-of-tree build.

```sh
build_dir=$(mktemp -d)
cmake -S . -B "$build_dir"
cmake --build "$build_dir" --target bg_rt_demo
"$build_dir/bg_rt_demo"
```

## T-009 int8 inference baseline (macOS)

| Platform | Compiler | Classifications | Median | Observed maximum |
| --- | --- | ---: | ---: | ---: |
| macOS 27.2.1 (26B131), arm64 | Apple Clang 21.0.0, `-O2` (Astra initial) | 10,000 | 25,000 ns | 758,166 ns |
| macOS 27.2.1 (26B131), arm64 | Apple Clang 21.0.0, `-O2 -Wpedantic` (Neon verify) | 10,000 | 24,917 ns | 145,833 ns |
| Ubuntu 24.04 x86_64 (Colab CPU VM) | GNU GCC 13.3.0, `-O2 -Wpedantic` (Neon verify) | 10,000 | 442,482 ns | 2,766,502 ns |

One run under the default scheduler cycled through the 32 prequantized windows in
`tests/nn_fixture.h` with the fixture weights. The monotonic clock bracketed each
`bg_nn_classify` call, including the first. Input quantization and statistics
were outside the timed interval. The median averages the two central samples.
The 758 µs observed maximum versus the 25 µs median is consistent with cold-cache
effects and preemption by the non-real-time macOS scheduler. The benchmark
cannot separate their contributions. The QNX timing budget still needs a target measurement.

To reproduce from the repository root on macOS:

```sh
build_dir=$(mktemp -d)
cmake -S . -B "$build_dir" -DCMAKE_C_COMPILER=clang
cmake --build "$build_dir" --target bg_nn_bench
"$build_dir/bg_nn_bench"
```

## T-001 — first QNX 8.0 target runs (2026-12-02, Windows desktop)

Host: Intel i5-11400F, 16 GB, Windows 11 → WSL2 Ubuntu 26.04 (KVM available). QNX SDP 8.0 (Build 141) installed in WSL2.
Target: `mkqnximage --type=qemu --arch=x86_64` (2 vCPUs, 1 GB). Binaries built with `qcc -Vgcc_ntox86_64` via `qnx/cmake/qnx-x86_64.cmake` and staged through `local/snippets/data_files.custom`.

QNX ran in QEMU inside WSL2 (two virtualization layers). Linux ran directly in WSL2 (one layer).

| Run (idle, 60 s, 1 kHz, `bg_rt_demo`) | p50 | p99 | max | overruns |
| --- | ---: | ---: | ---: | ---: |
| QNX 8.0 in QEMU, run 1 | 145 µs | 249 µs | 1.61 ms | 1 |
| QNX 8.0 in QEMU, run 2 | 180 µs | 248 µs | 0.50 ms | 0 |
| Linux WSL2, `chrt -f 80` | 130 µs | 141 µs | 0.22 ms | 0 |
| (macOS baseline, earlier, no RT) | 208 µs | 286 µs | 13.76 ms | 182 |

At idle, Linux with FIFO priority 80 recorded lower wake lateness than either QNX run.

Other guest results:
- `pidin info`: `CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB`, 2 processors.
- `test_lungd_smoke`: pass (silent). `test_boundary_parity`: normal-17 / double_trigger-1 / delayed_cycling-2, 12000 ticks each, max waveform error 0, identical breath boundaries.
- `test_supervisor.sh`: pass. Recovery: exit fault → ready 10.0 ms; stall fault → ready 139.9 ms; exit → ready 150.0 ms; fault → first fresh result 349.9 ms.
- `./supervisor ./aid`: runs continuously, results breath=1..644+ with classes 0–4 from the demo windows.
- `test_aid.sh`: passed on the QNX guest after the shell fix in `03f31c1`. The exit fault reached both READY and the first fresh result in 20.143 ms. [T-019 guest verification](#t-019-guest-verification-2026-12-02-same-desktop)

### T-001 load comparison (same desktop, 60 s × 1 kHz `bg_rt_demo` each)

The CPU load used 12 normal-priority `yes` processes on Linux, keeping all 12 host threads busy, and four shell busy loops on the two-vCPU QNX guest, keeping about two host threads busy. The disk load used a `dd` loop with 64 KiB blocks. Linux used `oflag=direct` and QNX used the default write mode. For the RT rows below, Linux used `chrt -f 80` and QNX used `on -p 60f` to launch the original demo at FIFO priority 60.

| Scenario | Linux WSL2 max / overruns | QNX 8.0 (QEMU in WSL2) max / overruns |
| --- | ---: | ---: |
| Idle, RT | 0.43 ms / 0 | 0.64 ms / 0 |
| **CPU hogs, RT** | **12.62 ms / 1,812** | **0.28 ms / 0** |
| CPU hogs, default priority | 104.2 ms / 1,597 | 15.97 ms / 50,268 |
| 2 hogs + disk I/O, RT | 7.96 ms / 33 | 2.34 ms / 3 |

p50/p99 (µs) — Linux: idle RT 128/141, hogs RT 8/2,943, hogs default 59/2,840, I/O RT 44/113. QNX: idle RT 197/258, hogs RT 36/102, hogs default 3,945/7,959, I/O RT 58/552.

Under CPU contention, the Linux FIFO-80 run recorded 1,812 of 60,000 wakes at least 1 ms late (maximum 12.62 ms). The QNX FIFO-60 run recorded zero (maximum 0.28 ms), and the QNX default-priority control recorded 50,268.

For a new guest run, use the [T-021 self-placement procedure](#t-021-guest-verification-2026-12-02-same-desktop). The Linux probe is `qnx/wsl/linux_loadtest.sh`.

### T-019 guest verification (2026-12-02, same desktop)

From `/data`, `sh test_aid.sh ./supervisor ./aid` exited 0 on the QNX 8.0 guest after `03f31c1` handled
QNX `ksh` returning 1 for `unset` on an absent variable under `set -e`. The test used exported demo windows
and sent `SIGKILL` to the first `aid` worker after it returned a result. From the detected exit fault, the
supervisor logged `fault_to_ready_ms=20.143` and `fault_to_fresh_ms=20.143`. The `Invalid argument
(need whole float32 [4][300] windows)` and `supervisor: Exec format error` lines come from the test's
negative cases for partial and writerless input.

### T-021 guest verification (2026-12-02, same desktop)

Guest verification was recorded in `c89b098` after a `qcc -Werror` build of `astra/T-021-rt-demo-role`
on top of `main` at `1dd7450`. From a default-priority QNX shell, `sh /data/loadtest.sh` ran 60,000 ticks at
1 kHz per row. For RT runs, `bg_rt_demo` printed `role=BG_LUNG_STEP policy=SCHED_FIFO priority=60 runmask=0x2`
(CPU 1) after applying the role. It locks memory and prefaults the stack before arming the timer. With the same
four hogs running, `--no-rt` reported `role=default`, inherited the shell's scheduling and skipped memory locking.

| Scenario (QNX 8.0, QEMU in WSL2) | p50 / p99 (µs) | max | overruns |
| --- | ---: | ---: | ---: |
| Idle, RT | 170 / 216 | 0.38 ms | 0 |
| **4 CPU hogs, RT** | **39 / 103** | **0.77 ms** | **0** |
| 4 CPU hogs, `--no-rt` | 3,944 / 7,954 | 15.96 ms | 50,257 |
| 2 hogs + disk I/O, RT | 39 / 95 | 0.24 ms | 0 |

This matches the earlier `on -p 60f` table: zero overruns under CPU load once the demo places itself, and about 50k with the same load at default priority. The disk-I/O row improved from 3 to 0 overruns.

The guest copy of `loadtest.sh` first failed in QNX `ksh` with `@: parameter not set` (`"$@"` with no arguments under `set -u`). Commit `55070b1` uses `${1+"$@"}`. The run above used the same script with `set -e` in place of `set -eu`.

## Live split-screen dashboard

Both `bg_live_demo` instances streamed to the dashboard on 2026-12-02 at 14:38 on the same desktop as T-001
and T-021, using `47870c1`. One **CPU hog** click sent the command to both via `dashboard/bridge.py --cmd-also`.
Each miss counts a timer wake at least 1 ms late in a 1 kHz demo loop. The CPU-hog counts are increases
during that interval. The dashboard reports rolling p99 over up to 10 seconds of ticks.

| Interval | QNX missed deadlines | Linux missed deadlines | QNX rolling p99 | Linux rolling p99 |
| --- | ---: | ---: | ---: | ---: |
| Idle, 10 s | 8 | 0 | — | — |
| CPU hog, 30 s | +12 | +26 | ≈0.55–0.85 ms | ≈0.1 ms |

QNX pinned its memory-locked loop to guest CPU 1 at FIFO 60 and its priority-5 hogs to guest CPU 0.
QEMU ran the same two-vCPU guest inside WSL2, with its host threads pinned to four WSL2 CPUs (`qnx/wsl/pin_cores.sh`). The stale second QEMU instance
was stopped. Stock Linux ran directly in WSL2 with `chrt -f 80`, and the hog threads dropped to `SCHED_OTHER`.
The T-001 and T-021 timer benchmarks used the same two-vCPU guest without host pinning. Total run length, tick counts, the guest
`pidin info` output, WSL2 processor count, per-side hog counts and raw log filenames were not recorded.
[Loop setup](../core/src/bg_live_demo.c#L119) · [Hog setup](../core/src/bg_live_demo.c#L171) · [QNX role priorities and placement](../core/src/platform_qnx.c#L172)

With real-time priority on both loops, the live timing gap largely disappeared. The eight QNX misses at idle
point to nested virtualization as a likely major source of QNX's misses in this run. The earlier comparison
used default priority for the Linux loop and has been retired. [D-015](decisions.md#d-015--2026-12-02--use-the-live-dashboard-to-show-ai-fault-isolation)

The dashboard demonstrates fault isolation. **Kill AI** simulates an inference pause and shows `restarting`
while breathing waveforms continue. The native QNX `SIGKILL` test exercises `supervisor` and `aid` separately.
Native `lungd` + `ctrl` per-cycle valve-command timing and standalone QNX `aid` inference timing remain unmeasured.
[Live capture commands](video-script.md#a-split-screen-dashboard-take) · [Native recovery test](#t-019-guest-verification-2026-12-02-same-desktop)
