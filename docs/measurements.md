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
Target: `mkqnximage --type=qemu --arch=x86_64` (2 vCPU, 1 GB). Binaries built with `qcc -Vgcc_ntox86_64` via `qnx/cmake/qnx-x86_64.cmake` and injected through `local/snippets/data_files.custom` (no guest networking yet: vtnet0 only has a 169.254.x link-local address).

**Nesting caveat:** QNX runs inside QEMU inside the WSL2 VM (two virtualization layers); Linux runs directly in WSL2 (one layer). The comparison below is therefore biased *against* QNX and must be disclosed as such.

| Run (idle, 60 s, 1 kHz, `bg_rt_demo`) | p50 | p99 | max | overruns |
| --- | ---: | ---: | ---: | ---: |
| QNX 8.0 in QEMU, run 1 | 145 µs | 249 µs | 1.61 ms | 1 |
| QNX 8.0 in QEMU, run 2 | 180 µs | 248 µs | 0.50 ms | 0 |
| Linux WSL2, `chrt -f 80` | 130 µs | 141 µs | 0.22 ms | 0 |
| (macOS baseline, earlier, no RT) | 208 µs | 286 µs | 13.76 ms | 182 |

Honest reading: idle, an RT-prioritised Linux in WSL2 beats nested QNX on raw lateness. Our claim must not be "QNX is faster"; it is fault isolation + bounded recovery (below) while still holding 1 kHz under virtualization. Loaded comparison (CPU hog / kill-AI) still TODO.

Other guest results:
- `pidin info`: `CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB`, 2 processors.
- `test_lungd_smoke`: pass (silent). `test_boundary_parity`: normal-17 / double_trigger-1 / delayed_cycling-2, 12000 ticks each, max waveform error 0, identical breath boundaries.
- `test_supervisor.sh`: pass. Recovery: exit fault → ready 10.0 ms; stall fault → ready 139.9 ms; exit → ready 150.0 ms; fault → first fresh result 349.9 ms.
- `./supervisor ./aid`: runs continuously, results breath=1..644+ with classes 0–4 from the demo windows.
- `test_aid.sh`: **stalls in its first (standalone) stage** — no 3×24-byte READY/BEGIN/RESULT records arrive on QNX with `BG_AID_PERIOD_MS=60000`. See handoff/astra.md T-019.
