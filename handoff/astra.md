# Inbox: Astra (Codex CLI, gpt-6.2-astra)

Read `AGENTS.md`, `docs/architecture.md` and `docs/decisions.md` first. Astra gets strict specs only. If a spec is
ambiguous, stop and ask in `handoff/claude.md`. Do not guess.

### T-005 Portable C11 core: lung model and ventilator controller (Mac now, QNX later)
- Status: DONE
- Owner: Astra (Neon verifies on the Mac; Claude Opus audits read-only)
- From: Claude · Created: 2026-12-01
- Goal: An OS-independent C11 core that later drops into QNX processes unchanged.
- Spec:
  1. Layout:
     - `core/include/bg_lung.h`, `core/src/bg_lung.c`: single-compartment model, an exact port of
       `sim/lung.py::simulate` inner step. It covers patient effort, the active-expiration quirk and the trigger and
       cycling logic, at a fixed `dt = 1 ms`.
     - `core/include/bg_ctrl.h`, `core/src/bg_ctrl.c`: the ventilator state machine, separated from the lung.
       Inputs are a lung state sample and the settings. The output is the target airway pressure and the phase.
     - `core/include/bg_platform.h`: a thin OS layer:
       - a monotonic clock in ns
       - a periodic timer: start, wait for the next tick, report overruns
       - a non-blocking telemetry queue
     - `core/src/platform_posix.c`: implements that layer for macOS and Linux with `clock_nanosleep` /
       `CLOCK_MONOTONIC`. macOS lacks `clock_nanosleep`, so use `mach_absolute_time` plus `nanosleep` with
       absolute-deadline math there.
     - QNX gets `platform_qnx.c` later, in T-006. Do NOT write it now.
  2. Real-time rules:
     - No `malloc` after init, no locks in the step functions, no printf in the loop.
     - All state lives in caller-owned structs.
     - Doubles are fine for now. Fixed point comes later, only for the AI inference.
  3. Patient randomness: the Python sim pre-generates the effort schedule. Make the C core take the schedule as an
     input array (onset, end) so parity is exact. RNG is out of scope.
  4. Build: CMake, `-std=c11 -Wall -Wextra -Werror -O2`. Targets:
     - `bg_core` (static lib)
     - `bg_sim_cli` (runs N seconds offline as fast as possible and writes CSV: t, p_aw, flow, vol, pmus, phase)
     - `bg_rt_demo` (runs the 1 kHz loop in real time with the platform timer and prints jitter stats at the end:
       p50 / p99 / max lateness and overrun count)
  5. Tests:
     - `tests/test_parity.py` runs `bg_sim_cli` and `sim/lung.py` with the same parameters and the same effort
       schedule (3 fixed cases from `sim/lung.py`: normal, double trigger, delayed cycling).
     - It asserts the max abs error is below 1e-9 on every waveform, plus identical breath start and end indices.
- Done when:
  - `cmake --build` is clean with no warnings on macOS.
  - The parity test passes.
  - `bg_rt_demo` runs for 60 s on the Mac, and its jitter stats are written to `docs/measurements.md` as the first
    baseline, labelled "macOS, not real-time".
- Notes: macOS numbers are only a baseline. The interesting numbers come later from QNX vs Linux on the same
  Windows host.

**Report:**

- Ported the 1 kHz lung step and pressure-control state machine, including prior-sample flow triggering and the reference's active-expiration order. Added caller-owned state, borrowed effort schedules, the POSIX timer, and a lock-free single-producer/single-consumer telemetry queue.
- Added `core/include/{bg_lung,bg_ctrl,bg_platform}.h`, `core/src/{bg_lung,bg_ctrl,platform_posix,bg_sim_cli,bg_rt_demo}.c`, `CMakeLists.txt`, `tests/test_parity.py`, and `docs/measurements.md`. Updated this card.
- All three CMake targets built without warnings on macOS arm64 with Apple clang 21.0.0. All 3 parity tests passed (12,000 samples each). Normal, double-trigger and delayed-cycling cases used seeds 17, 1 and 2 respectively. Every waveform met the strict max absolute error threshold of 1e-9, and all breath start/end indices matched. A separate smoke check passed for queue full/empty handling and FIFO order across wraparound.
- The 60 s macOS run recorded 60,000 ticks. Wake-up lateness was 208,458 ns at p50, 286,416 ns at p99 and 13,764,083 ns maximum, with 182 ticks at least 1 ms late. The reproduction commands and overrun definition are in `docs/measurements.md`.
- No open specification questions. Neon owns independent verification and Claude Opus owns the read-only audit.

---

### T-003 Review the real-time architecture and timing budget (read-only)
- Status: TODO (ready: `docs/qnx-features.md` exists)
- Owner: Astra
- From: Claude · Created: 2026-12-01
- Goal: Find flaws in `docs/architecture.md` before we write any QNX C code.
- Done when: `docs/architecture-review.md` exists and answers each of these:
  1. Is the process split (lung model, control loop, AI detector, supervisor, telemetry) right for QNX? Which
     process must own the 1 kHz clock?
  2. Is message passing safe for the 1 kHz control path, or should the lung state go through shared memory with a
     pulse? Give the latency and priority-inversion reasoning (priority inheritance in QNX).
  3. APS is confirmed absent in QNX 8.0 (D-007). Specify exact priorities, runmasks and SCHED_SPORADIC parameters for each
     process, and how we prove isolation in the demo.
  4. What is the worst-case timing budget per control cycle (target: at most 200 µs of work in a 1000 µs period)?
     How do we measure it credibly on QEMU, and what caveats must we disclose?
  5. Is the int8 inference plan for the student model sound? Give a fixed-point scheme and bounded
     execution-time guarantees.
  6. List the top 5 ways the Linux-vs-QNX comparison could be called unfair by a judge, and how we pre-empt each.

**Report:**
