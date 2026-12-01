# T-003 · Real-time architecture review

**FIX before T-006.** Give the simulated lung the only 1 kHz clock. Each tick advances the patient and gives the controller one period to prepare the next command. An AI crash should remove a classification from the display while the pressure waveform and breath markers continue. This is a design for the Windows x86-64 QEMU target. T-001 still owes the image checks and target measurements. [Architecture under review](architecture.md) · [D-006 and D-007](decisions.md) · [Feature desk study](qnx-features.md)

## Correctness

### 1. Which processes and which clock?

Keep the process boundaries. A separate patient makes a stalled controller observable. A separate AI can be killed and restarted without touching either real-time process. Use this order on both guests:

1. Before arming the timer, initialize the simulation, prime command 0 with the existing controller's first-step input (no previous sample), and establish all connections and buffers.
2. At release `k`, the step thread in `lungd` consumes command `k`, advances the plant by 1 ms and publishes sample `k`, including the applied phase. It wakes `ctrl` and returns to waiting for its own timer.
3. On sample `k`, `ctrl` runs the controller at simulation time `(k + 1) × 1 ms` and publishes command `k+1` before the next release. It then waits for a sample. This preserves the model's existing use of the previous flow sample.

The current `bg_lung_step` calls `bg_ctrl_step` internally. T-006 needs a plant-only step with an explicit command. Preserve the previous applied phase for the active-expiration calculation and keep the combined wrapper for existing callers. Replay the three T-005 parity cases through the split path, including the first tick, waveform tolerance below 1e-9 and identical breath boundaries. The implemented controller triggers on flow and cycles on elapsed inspiratory time. Correct the v0 flow-cycling label. [Lung step](../core/src/bg_lung.c) · [Controller](../core/src/bg_ctrl.c) · [Parity tests](../tests/test_parity.py)

Use `timer_create(CLOCK_MONOTONIC, …)` in `lungd`. Block a dedicated timer signal before creating other threads, use `SIGEV_SIGNAL`, and let only the step thread accept it with `sigwaitinfo()`. Set `TIMER_TOLERANCE` to 1 ns on the disarmed timer, then arm with a separate `timer_settime(TIMER_ABSTIME, …)`, a future first release and a 1,000,000 ns interval. Check the sub-tick tolerance ability `PROCMGR_AID_HIGH_RESOLUTION_TIMER` and all setup results. A 1 ns request specifies timer mode. Actual wake-up latency must be measured. Record signal overruns with `timer_getoverrun()` and reconcile with the absolute release grid. [QNX high-resolution timers](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/timing_tolerance.html) · [Timer overruns](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/t/timer_getoverrun.html)

**Failure ownership.** On the first missing, stale or invalid command, `lungd` latches timed backup ventilation using the simulation's existing rate and phase settings. It owns the applied phase and last breath transition so backup can continue that phase without triggering an extra breath. An omitted plant tick is a waveform gap. Count every omitted release and resume on the absolute grid in backup. Require explicit reinitialization to leave backup. Loss of `lungd` itself ends the simulation. These are simulation fault semantics.

The `supervisor` polls progress every 10 ms on the shared CPU. It records backup entry, reaps a dead `aid` child with `waitpid()` using `WNOHANG` and starts a fresh worker with `posix_spawn()`. Detect a stalled worker by the age of its outstanding job or heartbeat while work is due. A quiet interval between breaths is normal. Tag results by worker generation and breath ID, invalidate old results on restart, and time recovery through the first fresh classification. `telemetryd` drains a separate bounded queue at 50 Hz and owns UDP. `chaos` injects the scripted faults. Only the RT pair can publish or apply valve commands.

### 2. How should lung state cross the process boundary?

**Use shared memory for state and one local pulse for notification.** At startup use `shm_open()` and `mmap(MAP_SHARED)` for two fixed, single-producer/single-consumer slots, one in each direction. Include the intended tick in each record. The producer writes only an empty slot and release-publishes it. The consumer acquire-checks it, copies once and release-marks it empty before reuse. The producer acquire-checks that release. Verify the aligned ownership atomics are lock-free on each target. This also protects multiword samples on preemption.

After publishing a sample, `lungd` calls `MsgSendPulse()` once on a preconnected `ctrl` channel. `ctrl` waits with `MsgReceivePulse()`, validates the sequence and publishes its response without a return pulse. The next plant tick checks the command slot once. Full slots, gaps, stale notifications and send errors are counted. Never spin, overwrite unread payloads or retry inside a tick. The command validity check and the local backup handle a lost wake-up or dead peer. Provision the wake channel with `ChannelCreatePulsePool()` at initialization and configure its exhaustion event explicitly (for this wake-only channel, `_NTO_CHO_CUSTOM_EVENT` with `SIGEV_NONE` permits a dropped wake). With the default exhaustion action the owner can receive SIGKILL. [QNX pulse delivery and errors](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/m/msgsendpulse.html) · [Channel and pulse-pool options](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/c/channelcreate.html)

An ordinary `MsgSend()` would wait for a receiver and then its reply. Small payloads can make that round trip cheap when both peers are ready. QNX queues requests by priority, lets the receiver inherit the sender's priority and can boost a busy server. A long handler already in progress, a lock, or a stalled server can still delay the reply. D-007's blanket claim about low-priority clients needs this qualification. The proposed path pays for one wake and dispatch and never requires the plant to wait for a response. Measure sample-publication to controller-start latency, including the context switch. [QNX message priority inheritance](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ipc_Priority_inheritance_messages.html) · [Server boost limits](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/ipc_Server_boost.html)

Keep `/dev/lung` for inspection and setup through `resmgr_attach()`. Give its dispatch thread a separate channel, a copied snapshot and the shared CPU. Accept settings before arming. Ordinary service requests may inherit client priority there. No resource-manager lock or client request reaches the step thread. [QNX resource-manager attachment](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/r/resmgr_attach.html)

### 3. What replaces APS, and how do we show isolation?

Use two guest vCPUs. CPU 1 runs the two real-time threads. CPU 0 runs the remaining application work. These are proposed thread settings for T-001 to check on the actual image. QNX 8.0 has no APS. [QNX APS availability](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.ide.userguide/topic/APS_view.html)

| Thread | Policy | Priority | Runmask and inherit mask | Sporadic parameters |
| --- | --- | ---: | --- | --- |
| `lungd` plant and timer | `SCHED_FIFO` | 60 | 0x2 | None |
| `ctrl` sample consumer | `SCHED_FIFO` | 59 | 0x2 | None |
| `supervisor` | `SCHED_FIFO` | 40 | 0x1 | None |
| `aid` single inference worker | `SCHED_SPORADIC` | 24 | 0x1 | Low 4, initial budget 2 ms, replenishment period 20 ms, max replenishments 1 |
| `lungd` device dispatch | `SCHED_FIFO` | 12 base | 0x1 | None |
| `telemetryd` | `SCHED_FIFO` | 10 | 0x1 | None |
| `chaos` CPU hog | `SCHED_FIFO` | 5 | 0x1 | None |

Set policy with `pthread_setschedparam()`. For `aid` use `sched_priority`, `sched_ss_low_priority`, `sched_ss_init_budget`, `sched_ss_repl_period` and `sched_ss_max_repl`. The proposed 2 ms budget leaves 1 ms for worker overhead if inference consumes its full 1 ms target. It allocates 10% of one vCPU at foreground priority. On depletion the worker drops below telemetry and the hog. It may still run whenever that CPU is free. QNX allows one pending replenishment. Use `_NTO_CHF_FIXED_PRIORITY` on the controller wake channel (pulse priority 59) and any AI input channel so a notification cannot change the intended scheduling priority. Keep inference free of priority-inheriting locks. If T-001 cannot enable sporadic scheduling, use FIFO 24 on CPU 0 and disclose that only priority and affinity were demonstrated. [QNX sporadic scheduling](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.sys_arch/topic/kernel_Sporadic_scheduling.html) · [Scheduling fields and abilities](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/topic/s/sched_param.html)

Set both masks with `ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, …)`. Both must match target CPU clusters. Keep `_NTO_CHF_INHERIT_RUNMASK` clear. Set each thread's intended masks before it serves work, including device dispatch and respawned workers. Check return values, read back masks, policies and priorities, and check the image's privileged-priority threshold (`PROCMGR_AID_PRIORITY` where required). Fail setup on a mismatch. A one-vCPU guest cannot demonstrate D-007 core separation. [QNX processor affinity](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/multicore_processor_affinity.html)

For the proof, record `pidin sched`, mask readbacks and per-CPU load. Saturate CPU 0 with the hog, spin the AI past its budget, then stall and kill the AI in marked intervals. Show its demotion and restart, RT thread placement, command deadlines and breath markers over the same intervals. A separate diagnostic trace with `tracelogger` on an instrumented kernel can show dispatch on each vCPU. Record any unavailable tooling in T-001. Guest pinning constrains application placement. Interrupts, services and Windows scheduling of the VM can still interrupt the controller. [QNX pidin](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/p/pidin.html) · [QNX tracelogger](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/t/tracelogger.html)

### 4. What must fit in a cycle, and what counts as a miss?

The proposed ceiling is **200 µs elapsed from plant wake to publication of the next command**, covering both threads. These allocations are engineering targets. The observed maximum and the worst possible time on the target are both unknown.

| Stage, in order | Allocation |
| --- | ---: |
| Check incoming command, choose normal or backup, advance lung once | 75 µs |
| Publish sample, record progress, issue pulse and dispatch controller | 40 µs |
| Validate sample, compute next command and phase | 45 µs |
| Publish command, timing stamps and bounded queue bookkeeping | 20 µs |
| Unallocated margin | 20 µs |
| **Total** | **200 µs** |

With 200 µs of work, wake lateness must stay below 800 µs to finish before the next release. Before arming, allocate and touch stacks, queues, schedule data and measurement storage. A dense schedule can make the lung's two effort cursors advance many entries in one step. Precompute the cursor positions per simulation tick at load time, or validate a maximum advance for the admitted schedule and exercise it. Cover effort onset, relaxation, active expiration, backup, full queues and late dispatch. Keep allocation, synchronous I/O, logging and unbounded retries outside both RT threads.

For scheduled release `r[k] = r[0] + k × 1,000,000 ns`, record the first userspace wake `w[k]` and a monotonic timestamp `f[k]` immediately after command publication. Report wake lateness `w−r`, elapsed work `f−w` and response time `f−r`. Count a work-budget breach above 200 µs. A command must be ready **before** `r[k+1]` for the next plant step. Count cycle `k` once if publication is absent or `f[k] >= r[k+1]`, or if the plant cannot consume the matching command at the next step. A quick backup action never erases a missed normal command. In backup, continue sampling and checking incoming commands each tick while the plant applies the backup command. Report deadline counts, omitted plant steps and time in each mode separately so a change of workload remains visible. Index the denominator by scheduled releases, including missing records and the final command check. The existing T-005 benchmark counts late wakes only. [Existing measurement definitions](measurements.md)

On the Windows host, script at least three 60 s runs per guest and condition, with identical startup and fault times. Include idle, hog, stalled AI and kill/restart. Store per-tick timestamps in preallocated per-writer arrays and join by tick after each run. Preserve the raw records, fault markers, script, command line and image/build identifiers. Compute p50, p99 and max for each interval, breaches, raw misses/scheduled cycles and misses per 10,000. Check actual phase transitions against the fault-free reference too. A command counter alone cannot establish that every simulated breath occurred.

Use guest `CLOCK_MONOTONIC` for both endpoints, measure back-to-back clock-read cost, record the guest clock resolution and compare total guest elapsed time with an independent host monotonic interval. Investigate pauses or clock divergence before interpreting a run. Keep profiler capture separate from headline runs. QEMU acceleration, virtual timers, host descheduling and shared caches affect the tail. Publish the largest observed sample and the exposure of each run. A finite VM run supports a measured claim for that configuration only.

### 5. Can the student meet its inference budget?

**The arithmetic has a finite bound. The 1 ms elapsed-time target still needs a QNX measurement.** Keep inference advisory, once per breath, on the shared CPU. Feed the four-channel, 300-sample window at 100 Hz. Assemble each window on CPU 0 from a separate bounded sample feed. Check sequence continuity before classifying. On gaps or worker loss mark the result unavailable for that breath. Ship only inference constants in the runtime model and check their byte count against D-004's 100 KB limit. Keep the 32 parity vectors in the test build. [Student contract](model-contract.md) · [C implementation](../core/src/bg_nn.c)

Normalize airway pressure, flow, volume and phase by 40, 2, 1 and 1 respectively, divide by the exported positive input scale, round halfway away from zero and clip to signed int8. Weights use symmetric per-output-channel int8, activations use per-tensor scale and zero point 0. Accumulate the dot in int32. Even the conservative largest magnitude, 160 × 128 × 128, fits. Add int32 bias in int64 and saturate to int32. Multiply by the exported plain int32 multiplier in int64, divide by `2^s` for `0 ≤ s ≤ 63` with the same rounding, and clamp ReLU outputs to [0, 127]. Average-pool 38 positions with rounded integer division. Use saturated int32 dense logits on a common scale and choose the lowest-index maximum.

The three padded convolutions execute 67,200, 192,000 and 194,560 multiply-accumulates. The dense layer adds 160, for **453,920 per classification** regardless of input or weights. Pooling, requantization and copies also have fixed dimensions. Scratch is caller/thread local with bounded stack use. Pre-touch the worker stack and model and check exported scales and shifts once at startup.

Run the trained export's 32 vectors against the Python integer reference for all five logits and the winning class. Measure classifier-only time for continuity with T-009, then bracket window preparation, quantization, classification and result publication for the full worker job. Report cold first use and at least 10,000 calls, idle and under load, with observed max and count above 1 ms. Time both kill-to-worker-ready and kill-to-first-fresh-result. A fixed operation count bounds work. Preemption, demotion and VM pauses affect elapsed time. The existing Colab CPU fixture run already reached 2,766,502 ns for classification alone. Report any target overrun and keep ventilation independent. [T-009 timing and reproduction](measurements.md)

### 6. Which five objections could change the Linux comparison?

| Judge's objection | Control and disclosure |
| --- | --- |
| 1. “One VM got a better machine.” | Same Windows x86-64 host, guest vCPU count, RAM, acceleration, host affinity and power plan. Record Windows, QEMU/hypervisor, CPU, guest kernel/image and clock source. Run one guest at a time in alternating order. Synchronize recordings by fault marker and label replay. Disclose any unavoidable VM difference. |
| 2. “Linux could use FIFO and affinity too.” | Identify the headline baseline as stock Linux with its actual kernel configuration, default `SCHED_OTHER` policy and permissions. Match application affinity, including the hog. Add a labeled run on the same Linux kernel with FIFO and equivalent priority ordering. Disclose the AI policy and differences from QNX sporadic scheduling. Scope conclusions to the tested configurations. |
| 3. “The two controllers did different work.” | Pin the same commit, optimized build settings, precision, model, simulation inputs and tick order. Check unloaded waveform and phase parity first. Match buffer sizes, notifications, timestamps and UDP rate across the two platform adapters. Record compiler versions and adapter differences. |
| 4. “The load was staged to make Linux lose.” | Replay the same fault schedule, worker count, compute loop, placement and duration. Measure achieved per-core load, record kill and restart events, and keep host activity comparable. A hog on the shared vCPU tests D-007 isolation. Report idle and stressed results even when both guests meet all deadlines. |
| 5. “The counter hides late work or cherry-picked runs.” | Use the same absolute releases, completion boundary, missing-record rule, warm-up and run lengths. Publish every repeat, raw counts, denominators, timing tails and breath markers. Keep camera, profiler and dashboard overhead equivalent. Label any observed zero with its run length and configuration. |

## Simplicity

Remove the second 1 kHz timer, per-tick device reads and writes, and any AI round trip from the valve path. Remove the supervisor from the RT-core box. Keep one heartbeat/progress check in the existing supervisor. A separate HAM dependency adds no evidence to this experiment.

## Clarity

Label the diagram “lung sample k → controller → command for tick k+1.” Put the AI result beside its breath ID. During a kill, show the AI outage and the continuing breath markers against the same time axis. This makes the isolation claim visible in the judging demo. [Judging map](judging.md)

## Craft

Use µs for cycle timing, ms for restart latency and a denominator beside every miss count. Name the counter “late or missing control commands.” Mark gaps in waveforms and classifications explicitly. Replace “under any load” with the recorded load, duration and result.

## Verdict

**FIX** for architecture v0, in impact order:

1. Make the lung clock and the sample-to-next-command order explicit, including backup and parity at the process boundary.
2. Replace the synchronous device path with bounded publication and specify how stale or missing commands are counted.
3. Record the verified D-007 thread placement, timer mode and observed AI scheduling on the Windows QNX image.
4. Gate the 200 µs cycle and 1 ms inference claims on separate target measurements.
5. Apply the same command deadline and stress protocol to both guests and publish all outcomes.

The six design questions are answered. Neon owns target verification and the handoff to Opus for independent audit.
