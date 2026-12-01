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
