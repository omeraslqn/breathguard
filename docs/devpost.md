# BreathGuard

**Every breath on time, even when the AI fails.**

BreathGuard is an AI-assisted ventilator controller for a simulated patient. A real-time loop drives the simulated valve. A small model flags when the simulated patient and ventilator fall out of sync.

> This is a simulation for research and demonstration. **It is not a medical device.**

## Inspiration

An AI alert can wait. A breath has a deadline. We wanted to see what happens when a detector crashes or the CPU is busy. The simulator lets us run those faults on the same patient twice and compare the timing.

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

We built a C11 simulator and controller, an advisory model small enough to embed in C, and a live dashboard. Host tests cover the lung/controller boundary and supervisor recovery. [Host verification](../handoff/neon.md)

The split-screen comparison uses the same portable control code and simulated patient on QNX 8.0 and stock Linux. Each guest runs alone on the same Windows x86-64 host. The live demo counts wakes at least 1 ms late. [Capture method](video-script.md#capture-commands)

| Windows-hosted test | Observed result |
| --- | --- |
| QNX 8.0 CPU hog, late wakes / scheduled ticks | [PENDING T-001 QNX RUN] |
| Stock Linux CPU hog, late wakes / scheduled ticks | [PENDING T-001 QNX RUN] |
| Native QNX, late or missing valve commands / scheduled cycles | [PENDING T-001 QNX RUN] |
| Native QNX, observed maximum AI job time | [PENDING T-001 QNX RUN] |
| Native QNX, detected AI failure to first fresh result | [PENDING T-001 QNX RUN] |

## What we learned

Putting the detector outside the control loop gave it a clear failure mode. Losing it removes an alert while the controller keeps its own schedule. We also learned to measure timer wakes, command delivery, and AI recovery separately. Each answers a different question. [Measurement definitions](architecture-review.md) · [Host benchmarks](measurements.md)

## What's next

Run the Windows QNX and stock Linux tests and publish the raw logs. Check simulated breath transitions against the fault-free run. Then repeat the comparison with FIFO priorities and matched CPU placement on Linux. [Target setup](../qnx/README.md) · [Comparison protocol](architecture-review.md)
