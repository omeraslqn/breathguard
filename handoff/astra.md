# Inbox: Astra (Codex CLI, gpt-6.2-astra)

Read `AGENTS.md`, `docs/architecture.md` and `docs/decisions.md` first. Astra gets strict specs only. If a spec is
ambiguous, stop and ask in `handoff/claude.md`. Do not guess.

### T-012 Supervisor observes and records lungd backup entry

- Status: DONE (host-verified; QNX guest end-to-end run pending, see report)
- Owner: Neon (Antigravity Gemini); Astra → Neon because Codex quota was exhausted. Review fixes by Claude Sonnet in `/swarm` (D-012)
- From: Opus T-011 audit (C4) · Created: 2026-12-01
- Goal: Make the plant's transition to timed backup visible in the supervisor log.
- Done when: Stopping ctrl produces one supervisor event identifying lungd backup entry and the observed plant tick. Repeated reads during the same outage produce no duplicate events. The plant continues stepping independently.
- Notes: Pre-READY non-126 crash recovery currently respawns every 10 ms without backoff (acceptable for demo; note or leave as intended). Also deferred from T-011 Opus round-2 audit: move `lungd --self-test` out into `tests/` and replace hard-coded pulse priority 59 in `bg_pulse_send` with a named constant.

**Report:**
- [`qnx/supervisor/supervisor.c`](../qnx/supervisor/supervisor.c) takes an optional second argument `[LUNG_PATH]` (e.g. `/dev/lung`). Once per 10 ms cycle it opens and reads the path with a single `read()`, parses `tick=` and `backup=`, and logs `backup source=lungd observed_tick=<N>` once on each transition from `backup=0` to `backup!=0`. `observed_tick` is the tick seen at the 10 ms poll (up to ~10 ms after entry, more under load), not the tick where backup began. `open`/`read` on QNX are synchronous messages to lungd's resource manager (bounded, priority-inherited), so the poll is not described as non-blocking. The plant thread is untouched.
- Latching: lungd holds `backup` until lungd restarts. Detection can re-arm only across a lungd restart, and is missed if the new lungd enters backup before the next poll.
- Named the shared controller pulse priority `BG_CTRL_PRIORITY = 59` in [`core/src/platform_qnx.c`](../core/src/platform_qnx.c) and documented `[LUNG_PATH]` in [`qnx/README.md`](../qnx/README.md).
- Added [`tests/test_supervisor_backup.sh`](../tests/test_supervisor_backup.sh) (CTest `supervisor_backup`, host-only because it uses fractional `sleep`). It checks `backup source=lungd observed_tick=2680` once and no duplicates on later backup ticks, using a file stand-in for `/dev/lung`.
- **Review (Claude Opus, cross-family, board #3): FIX.** Applied: (a) dropped the `lung_observer` struct (`bool *in_backup`); (b) dropped `parse_u64_field` for `sscanf` + `strstr`; (c) single `read()`; (d) removed both `EINTR` retry loops (the next 10 ms cycle retries); (e) removed `O_NONBLOCK`. Renamed the field `tick=` → `observed_tick=`, fixed the "non-blocking" and "re-arms" wording, and split the README sentence. `poll_lung` shrank from ~50 to ~17 lines.
- **Pending (T-001, Windows QNX session):** the QNX guest end-to-end run (stop `ctrl` with a real `lungd` and `/dev/lung`) is not done. The done-when is shown only with the file stand-in on the host.
- **Deferred T-011 items, left as-is / follow-up:** (1) move `lungd --self-test` into `tests/` (follow-up); (2) pre-READY non-126 respawn backoff (left as-is; acceptable for the demo).
- Verification after fixes (macOS, out-of-tree CMake in a temp dir): `ctest` 6/6 PASS; `supervisor_backup` 10/10 under `--repeat until-fail:10`. Branch `neon/T-012`, not merged to `main`.

---

### T-011 Prepare the QNX 8.0 runtime layer on Mac

- Status: DONE (Opus round-2 SHIP)
- Owner: Astra
- From: Ömer · Created: 2026-12-01
- Goal: Prepare the two-vCPU x86_64 guest build, plant and AI supervision for Windows target verification.
- Done when:
  - The host C11 build is warning-free under `-Wall -Wextra -Wpedantic -Werror`. The named-memory smoke test passes on an unrestricted host.
  - The plant and ctrl peer match `bg_lung_step` over all 36,000 T-005 ticks with maximum waveform error below 1e-9 and identical breath boundaries. Losing commands mid-inspiration preserves phase and pressure and admits zero extra flow-triggered breaths.
  - The supervisor terminates on a pre-READY setup exit and recovers a fresh result after a worker kill, a stalled job and a post-READY exit 126.
  - The QNX build exposes separate `ctrl` and `lungd` binaries. Each locks memory and pre-touches its RT thread's stack before the control loop. The guest guide covers startup and verification.

**Report — initial implementation**

- Added `core/include/bg_qnx.h`, `core/src/platform_qnx.c` and `bg_exchange.c`. Native timer, pulse and scheduling calls are under `#ifdef __QNX__`. Each thread checks its policy, priority and both CPU masks. Host builds link `platform_posix.c` and return `ENOTSUP` for native hooks. Both builds use the same mapped SPSC slots and the queue extracted into `bg_queue.c`.
- Updated `bg_platform.h` and `bg_lung.{h,c}` for native timer state and an explicit plant command. Added `qnx/lungd/` with a controller peer, latched timed backup, and a QNX-only read-only resource manager on CPU 0. Its snapshot copies remain independent of the 1 kHz plant on CPU 1.
- Added `qnx/supervisor/`, the x86_64 toolchain and CMake targets. The portable supervisor polls every 10 ms, reaps and replaces workers, rejects old generations, and reports time to readiness and a fresh result. Defaults allow 2 s for startup and 100 ms for an outstanding job.
- Mac arm64, Apple Clang 21.0.0: `cmake -S . -B build` and `cmake --build build --clean-first --parallel` succeeded with zero warnings under `-std=c11 -Wall -Wextra -Wpedantic -Werror`. `ctest --test-dir build --output-on-failure` reported **4/4 passed**, also **4/4** with ASan and UBSan. The sandbox denied named `shm_open` creation, so the host smoke exercised two shared mappings of a temporary file. The supervisor smoke reaped two workers across a kill and a stall and accepted generation three.
- All three simulator parity cases passed. A separate replay through the split command and sample slots matched the same Python waveform tolerance and breath boundaries over 36,000 samples. An external worker run also checked crash recovery, stale-result rejection and child cleanup on supervisor shutdown.
- Neon owns the Opus audit and commit. The native qcc build, kernel behavior and timing measurements await Windows/QEMU. Build and guest run commands are in the [QNX guide](../qnx/README.md#t-011-plant-and-supervisor).

**Opus round-1 audit and fixes · 2026-12-01**

Opus returned **FIX**. The review called for a reproducible parity test, correct handling of worker exit 126, memory locking before arming, a separate controller executable and clearer guest instructions. Supervisor observation of backup entry is tracked in T-012.

- Added `tests/test_boundary_parity.c` to CTest. The production plant, controller peer and SPSC slots matched all five numeric fields and every phase in normal-17, double_trigger-1 and delayed_cycling-2. Each ran for 12,000 ticks with maximum absolute error 0. A fourth run removed commands during a patient-triggered pressure rise and checked the remaining pressure ramp, cycle end and next timed breath despite above-threshold expiratory flow.
- Moved fault injection into `tests/test_supervisor.sh` and `tests/supervisor_worker.c`. The supervisor now accounts for buffered READY on exit and reserves fatal status 126 for setup. The driver observed the kill, stall, post-READY exit, reaps and fresh generation-four result. A missing worker terminated supervision during setup.
- Split portable slots into `bg_exchange.h` and the peer into `qnx/ctrl/`. Removed the descriptor mapping API, temporary-file fallback and host stub assertions. The QNX setup in both RT threads now requires successful memory locking and a 16 KiB stack pre-touch. Updated the snapshot units, pulse-pool and runmask comments, waveform-gap semantics and guest instructions.
- Apple Clang 21.0.0 built every host target with zero warnings under the required C11 flags. In Codex's sandbox, CTest passed 4 of 5 (`lungd_smoke` hit `EPERM` on `shm_open`). The parity CTest used in-memory slots. The other four CTests also passed with ASan and UBSan. All three Python T-005 parity tests passed. Native locking, scheduling and timing await the Windows/QNX guest.
- **Neon unrestricted verification (2026-12-01):** Outside the sandbox on macOS arm64 (Apple Clang 21.0.0, `-std=c11 -Wall -Wextra -Wpedantic -Werror`), clean out-of-tree CMake build + `ctest --output-on-failure` passed **5/5** (`nn_fixture`, `nn_student`, `lungd_smoke` using real named `shm_open`, `boundary_parity`, `supervisor_restart`) in 0.80 s, and `pytest tests/test_parity.py` passed **3/3**.

**Review (Claude Opus, round-2 read-only · 2026-12-01) · Verdict: SHIP**
- Confirmed C1 (`tests/test_boundary_parity.c` + latched backup), C2 (buffered READY read + exit 126 setup gate + production loop stripped of test hooks), C3 (`mlockall` + 16 KiB stack pre-touch), SPSC `shm_open` without tmpfile fallback, and `/dev/lung` units (`p_aw_cmH2O`, `flow_Lps`). Applied commit-time items: removed unused `Threads::Threads` from `ctrl`/`supervisor`/`test_boundary_parity`, added `Notes:` to `T-012`, and recorded unrestricted CTest 5/5 above.

---

### T-009 Portable int8 inference engine in C (parallel with T-007)
- Status: DONE
- Owner: Astra (dispatched by Neon via `codex exec`; Opus audits)
- From: Claude · Created: 2026-12-01
- Goal: Bit-exact C implementation of the integer path in `docs/model-contract.md`, with bounded execution time.
- Done when:
  - `core/include/bg_nn.h` and `core/src/bg_nn.c` exist, with no malloc, no floats in the inference path, and fixed
    loop bounds. The API is `bg_nn_classify(const bg_nn_model*, const int8_t x[4][300], int32_t logits[5])` returning
    the class.
  - The input quantizer `bg_nn_quantize_input` converts the window from float (physical units) to int8 using the
    contract's scales.
  - Tests use a placeholder `tests/nn_fixture.h`: random weights plus expected logits, generated by a small numpy
    integer reference you write (`tests/nn_ref.py`), using the same rounding rules.
  - CTest runs the C engine against it bit-exactly. When `colab/export/student_v1.h` arrives from T-007, the same test
    runs on it.
  - `bg_nn_bench` reports worst-case and median inference time over 10,000 runs. Add it to `docs/measurements.md`
    (macOS baseline).
  - Builds warning-free with **GCC and Clang** (`-Werror`). qcc is GCC-based.

**Report:**

- Implemented `bg_nn_classify` and `bg_nn_quantize_input` in `core/include/bg_nn.h` and `core/src/bg_nn.c`. Classification uses fixed v1 loop bounds, per-call scratch, integer convolutions, rounded average pooling and lowest-index argmax. Float operations are confined to the physical-input quantizer.
- Added the seeded NumPy reference, generated fixture, export adapter, C parity test and 10,000-call benchmark under `tests/`. Updated CMake and documented the T-007 array declarations in `docs/model-contract.md`. A rebuild detected a fixture copy at the export path and ran both CTests in a temporary source tree. The trained T-007 header is pending.
- Apple Clang 21.0.0 built every target with `-std=c11 -Wall -Wextra -Werror`. All 160 logits and all 32 predictions matched exactly. Quantization, clipping and tie checks passed, including under AddressSanitizer and UndefinedBehaviorSanitizer. The three existing simulator parity cases passed. Regenerating the fixture reproduced it byte for byte.
- The macOS arm64 run measured 25,000 ns median and 758,166 ns observed maximum. Commands and measurement scope are in `docs/measurements.md`.

**Opus audit fixes**

- Documented the exact convolution formula, plain int32 multiplier and shift range in `docs/model-contract.md` and `core/include/bg_nn.h`. The header also documents the C11 casts for mutable input windows and the classifier's stack use. Public function signatures are unchanged.
- Made the convolution input const and named the layer dimensions, stride, padding and row pitches in `core/src/bg_nn.c`.
- Isolated the quantizer test from the tie test in `tests/test_nn.c`. A mutable physical window now passes through quantization and classification, with all five logits and the class checked against the reference.
- Enabled CTest directly and added `-Wpedantic` in `CMakeLists.txt`. Removed the vector-count macro from `tests/nn_vectors.h` and used array sizes in the test and `tests/bg_nn_bench.c`. Updated `docs/measurements.md` to explain the original timing spread and removed the checksum sentence.
- Apple Clang 21 built every target with `-std=c11 -Wall -Wextra -Wpedantic -Werror`. CTest passed all 32 fixture vectors and the mutable-window test. A temporary fixture copy at the student export path triggered reconfiguration and both tests passed. The macOS benchmark completed 10,000 calls with a 29,458 ns median and a 105,041 ns observed maximum.

**Neon verification & Opus audit (2026-12-01):**

- Neon verified `-std=c11 -Wall -Wextra -Wpedantic -Werror` on **Apple Clang 21.0.0** (`ctest nn_fixture`: 1/1 passed; `pytest tests/test_parity.py`: 3/3 passed; `bg_nn_bench`: 24,917 ns median, 145,833 ns max) and on **GNU GCC 13.3.0** (Ubuntu 24.04 CPU Colab VM, session terminated afterwards: CMake build + `ctest` passed; `bg_nn_bench`: 442,482 ns median, 2,766,502 ns max).
- **Claude Opus** re-audited commit `952a672` (`--permission-mode plan`) and returned **Verdict: SHIP** (all 5 prior FIX items resolved; zero blocking issues). Merged `astra/T-009` to `main`.

---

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
- Status: DONE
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

- Answered all six questions in [the architecture review](../docs/architecture-review.md). The verdict on v0 is **FIX**. Give `lungd` the only 1 kHz timer and hand a sequenced sample to `ctrl` by shared memory and pulse. Preserve the portable core's previous-sample order and let the lung apply backup if a command is missing.
- Specified D-007 priorities, runmasks and AI replenishment parameters, a 200 µs cycle budget, the fixed integer inference workload, and five controls for the Linux comparison. These are design targets. QNX timing and image availability await T-001 on Windows.
- **Cross-family review (Neon / Gemini, 5-question format per `docs/quality-bar.md`, saving Opus quota for C/QNX code in T-006):**
  1. *Correctness:* Verified all 6 answers against `core/src/bg_lung.c`, `docs/qnx-features.md`, `docs/decisions.md` (`D-007`), and `docs/model-contract.md`. Budget sums to 200 µs (`75+40+45+20+20`), MAC count matches `453,920`, and pulse-pool exhaustion (`_NTO_CHO_CUSTOM_EVENT` / `SIGEV_NONE`) avoids `SIGKILL`.
  2. *Simplicity:* Cuts the second 1 kHz timer, synchronous per-tick `/dev/lung` reads/writes on the RT path, AI coupling in valve control, and unnecessary `ham` complexity.
  3. *Clarity:* Crisp tables for D-007 thread priorities/runmasks/sporadic params and the 5 Linux-vs-QNX fairness controls; design targets clearly separated from QNX target measurements.
  4. *Craft:* Consistent `µs`/`ms` units, explicit miss denominators, and honest disclosure of QEMU/Windows VM caveats.
  5. *Verdict:* **SHIP** — merged `astra/T-003` into `main` (ready for `T-001`/`T-006`).

<a id="t-019"></a>

## T-019 — `test_aid.sh` stalls on the QNX guest (from Claude, 2026-12-02)
On the real QNX 8.0 QEMU guest, `sh test_aid.sh ./supervisor ./aid` hangs forever in the first stage (`env BG_AID_PERIOD_MS=60000 aid 1` + `dd bs=24 count=3`). `./supervisor ./aid` alone works (continuous results). Likely the first RESULT is gated on the first 60 s period (or stdout is buffered when it is a FIFO). Fix so READY/BEGIN/RESULT for breath 1 are emitted and flushed immediately at start, keep the "lost wakeup fails" intent, and add a guest timeout fallback (QNX ksh has no `timeout`). Evidence: docs/measurements.md "T-001". Cross-family review by Claude before merge.

- Status: DONE (host-verified & Claude Opus SHIP; QNX guest confirmation pending T-001)

**Report · 2026-12-02**

The original worker accepted generation `1` and period `60000`. It issued one direct 24-byte `write` per event and called `wait_release` only after the first classification. The original host binary produced READY, BEGIN and RESULT before the first release. Two host probes isolated paths that could stall the standalone test.

| Launch condition | Original `aid` | Updated `aid` |
| --- | --- | --- |
| Full stderr pipe, writable stdout | Startup banner blocked before READY. Zero stdout bytes at 1 s. | All 72 bytes arrived within 1 s. SIGTERM exit 0. |
| SIGTERM blocked across exec | All 72 bytes arrived. Still running 1 s after SIGTERM because `pselect` restored the inherited mask. | All 72 bytes arrived within 1 s. SIGTERM exit 0. |

On the host, the stall reproduces when a full stderr pipe blocks the startup banner, when SIGTERM arrives masked across `exec`, or when QNX `ksh` expands `stop()` as its job-control alias. The exact blocking call on the QNX guest (no shell trace in the T-001 log) remains unconfirmed until re-run on target. [T-001 guest observations](../docs/measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop) · [QNX ksh reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/k/ksh.html)

- [aid.c](../qnx/aid/aid.c) removes the successful-startup stderr write and enables SIGTERM and SIGINT after installing their handlers. The atomic mask swap in `pselect` still covers the check-to-sleep race. The QNX scheduling setup still precedes READY.
- [test_aid.sh](../tests/test_aid.sh) launches the binary directly, captures regular files and checks the exact generation, breath, event and class of all three startup records. The 8 s shell watchdog covers the whole run (startup, shutdown, recovery, replay and fixture tools). Cleanup allows one second for a live supervisor to reap its worker before escalation. The writerless FIFO remains an invalid-input fixture. The [guest guide](../qnx/README.md) gives the direct invocation, and [Neon’s inbox](neon.md#t-019-verify-detector-startup-on-the-windows-qnx-guest) tracks target verification.
- Astra sandbox C11 build passed (`6/7` CTest; `lungd_smoke` denied `shm_open` in sandbox); host sh/ksh/dash fault injections hit status 124 cleanly; `aid_supervised` passed `10/10` (`34.33 s`).
- **Neon unrestricted verification + Claude Opus review (2026-12-02):** Out-of-tree CMake + `ctest` passed **7/7** on macOS arm64 (including `lungd_smoke` and `aid_supervised`). Claude Code CLI (`--model opus --permission-mode plan`) returned **`Verdict: SHIP`**; Opus polish items (comment/mkfifo cleanup, `"whole run"` watchdog note, report trim) applied and re-verified (`7/7`). QNX guest run + `docs/measurements.md` line 68 update await Windows `T-001`.

---

## T-021 — `bg_rt_demo` must set its own RT role on QNX (from Claude, 2026-12-02)

- Status: IN PROGRESS (host-verified; awaiting Windows qcc -Werror compile and sh /data/loadtest.sh guest run per Opus audit)

On QNX `bg_rt_demo` runs at default priority 10 (it never calls `bg_qnx_set_role`), so under load it collapses (50,268 overruns). With `on -p 60f` it holds 0 overruns under 4 CPU hogs. Make `bg_rt_demo` call `bg_qnx_set_role(BG_LUNG_STEP)` on QNX (keep POSIX path unchanged), print the applied policy/priority/runmask in its output, and update docs/measurements.md invocation. Claude reviews.

**Report:**

- `core/src/bg_rt_demo.c` now relies on `bg_timer_start` to block the timer signal. `core/include/bg_qnx.h` defines both role priorities, and `core/src/platform_qnx.c` uses the shared definitions. The existing T-021 edits in `qnx/wsl/guest/loadtest.sh` and `docs/measurements.md` cover the RT and default-priority runs.
- On macOS, the out-of-tree Apple Clang 21 build passed with `-Werror`. Six of seven CTest tests passed. The sandbox denied named shared-memory setup for `lungd_smoke` (`Operation not permitted`). `sh -n qnx/wsl/guest/loadtest.sh` and `git diff --check` passed.
- Pending on Windows: compile with QNX `qcc -Werror`, then run `sh /data/loadtest.sh` from a default-priority shell in the QNX guest and record the role and overrun counts.
