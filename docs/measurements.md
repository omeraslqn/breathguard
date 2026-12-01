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
