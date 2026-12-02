# BreathGuard

**Every breath on time, even when the AI fails.**

BreathGuard is an AI-assisted ventilator controller for a simulated patient. A real-time loop drives the simulated valve. A small model flags when the simulated patient and ventilator fall out of sync.

> This is a simulation for research and demonstration. **It is not a medical device.**

## Inspiration

An AI alert can wait. A breath has a deadline. We put the detector in its own process so the 1 kHz control loop can run independently while the supervisor recovers the worker.

## What it does

The controller updates the simulated lung every millisecond. If the controller misses a valve command, the lung switches to a timed backup rhythm. The AI can flag asynchrony for the operator. Valve commands come from the controller or the backup rhythm. A dashboard shows pressure, flow, volume, AI status, and the timing count from the live demo. [Architecture](architecture-review.md)

## How we built it

- **QNX 8.0 control path.** The simulated lung (`lungd`) owns the 1 kHz clock and exposes read-only snapshots through the `/dev/lung` resource manager. The lung and controller (`ctrl`) exchange samples and commands through single-producer, single-consumer (SPSC) slots in shared memory. A QNX pulse wakes the controller to prepare the next command.
- **Scheduling and recovery.** QNX runmasks pin the lung step and controller to guest CPU 1 under `SCHED_FIFO`. The detector (`aid`) runs on CPU 0 under `SCHED_SPORADIC`, which caps its time at elevated priority. A supervisor restarts the detector after an exit or a missed job deadline. [QNX run guide](../qnx/README.md)
- **Model.** We trained a teacher on synthetic breaths in Colab on a T4, distilled it into a student, and exported the student to int8 for inference in C. Under D-010, we accepted the 50,000-window T4 run. The export is **9,272 B** and scored **0.9108 macro-F1** on 5,000 held-out synthetic windows. [D-010](decisions.md#d-010--2026-12-01--skip-a100-run-accept-t4-smoke-gate--980-agreement--090-int8-f1) · [Test metrics](../colab/export/metrics.json)

## Challenges we ran into

- **Adaptive partitioning.** QNX 8.0 removed the Adaptive Partitioning Scheduler (APS). Under D-007, we used FIFO priorities, runmasks, and a sporadic budget for the AI. [D-007](decisions.md#d-007--2026-12-01--no-adaptive-partitioning-in-qnx-80-use-priorities-and-core-pinning) · [QNX APS reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.ide.userguide/topic/APS_view.html)
- **Memory locking.** `mlockall(MCL_CURRENT | MCL_FUTURE)` keeps the QNX loop's memory resident. An in-process memory pressure fault would also wire the new allocation. The QNX demo skips that fault. The split-screen test uses a CPU hog. [Fault handling](../core/src/bg_live_demo.c)
- **Int8 parity.** Quantization can change the winning class. Float and int8 agreed on 98.12% of held-out windows. The C implementation matched the Python integer reference bit for bit on 32 test vectors. [Model results](../README.md#distilled-int8-student-model)

## Accomplishments

We built a C11 simulator and controller, an advisory model small enough to embed in C, and a live dashboard. We booted QNX 8.0 with two vCPUs in QEMU inside WSL2 Ubuntu 26.04 on Windows 11. The guest reported `CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB` and **2 processors**.

- **Breath parity on QNX.** `test_boundary_parity` ran `normal-17`, `double_trigger-1` and `delayed_cycling-2` for 12,000 ticks each. Maximum waveform error was 0 and breath boundaries were identical.
- **Bounded supervisor recovery on QNX.** In the fault test, replacement workers reported READY at 10.0 ms (exit), 139.9 ms (~140 ms, stall) and 150.0 ms (exit). The first fresh result arrived at 349.9 ms (~350 ms). All four timestamps start at the first detected fault in the sequence.

### Timer wakes under load

Each `bg_rt_demo` run scheduled 60,000 ticks at 1 kHz over 60 s. Overruns count timer wakes at least 1 ms late.
On the same Windows host, stock Linux ran directly in WSL2 through one virtualization layer. QNX ran in QEMU inside WSL2 through two. The RT runs used `chrt -f 80` on Linux and `on -p 60f` on QNX.

Linux's 12 normal-priority hogs kept all 12 host threads busy, allowing Hyper-V to preempt WSL2 vCPUs. Four normal-priority hogs in the two-vCPU QNX guest kept about two host threads busy. In the disk I/O runs, Linux used `dd` with `oflag=direct` and QNX used `dd`'s default write mode.

| Scenario | Linux WSL2 max lateness / overruns | QNX 8.0 max lateness / overruns |
| --- | ---: | ---: |
| Idle, RT | 0.43 ms / 0 | 0.64 ms / 0 |
| CPU hogs, RT | 12.62 ms / 1,812 | 0.28 ms / 0 |
| CPU hogs, default priority | 104.2 ms / 1,597 | 15.97 ms / 50,268 |
| 2 hogs + disk I/O, RT | 7.96 ms / 33 | 2.34 ms / 3 |

Linux had lower raw wake lateness at idle. With CPU hogs at RT priority, Linux measured 8 µs at p50 and 2,943 µs at p99. QNX measured 36 µs at p50 and 102 µs at p99. In the CPU-only tests, QNX recorded zero overruns with FIFO priority 60 and 50,268 at default priority. In T-001, `on -p 60f` set that priority externally. T-021 (pending) will move the setup into `bg_rt_demo` with `bg_qnx_set_role(BG_LUNG_STEP)`. [T-001 load measurements](measurements.md#t-001-load-comparison-same-desktop-60-s--1-khz-bg_rt_demo-each)

## What we learned

The supervisor can restart an advisory worker without involving it in valve control. Timer wake lateness describes the clock, command deadlines describe delivery to the plant, and recovery time describes when advice is available again. [Measurement definitions](architecture-review.md)

## What's next

Guest networking and the live dashboard split-screen capture are pending. The native `lungd` + `ctrl` valve-command deadline table, live `aid` recovery timing and full AI job timing on QNX are also pending. [Target setup](../qnx/README.md) · [Capture method](video-script.md#capture-commands)
