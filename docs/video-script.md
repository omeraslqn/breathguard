# BreathGuard video script

**Every breath on time, even when the AI fails.**

**Runtime 2:40.** Record at 1080p. Use voice and room tone only. No music. Keep both panels the same size, with the same axes and units. Leave the counters and fault marker visible through the comparison.

## Timeline and shot list

| Time | Shot and edit | Voiceover |
| --- | --- | --- |
| 0:00–0:05 | Open on a live pressure waveform. Show BreathGuard over it. | Every breath on time, even when the AI fails. |
| 0:05–0:10 | Keep the waveform moving. Put the disclaimer on screen. | This is a simulation for research and demonstration. It is not a medical device. |
| 0:10–0:15 | Cut to the T-001 `bg_rt_demo` results, left **QNX 8.0 · QEMU inside WSL2 · 2 virtualization layers** and right **Stock Linux · WSL2 · 1 layer**. Caption **Separate 60 s runs · same Windows host · 1 kHz**. | Same timer test, same Windows host. QNX ran one virtualization layer deeper. |
| 0:15–0:25 | Show **CPU hogs · RT** and label **Wakes at least 1 ms late / scheduled ticks**. QNX `on -p 60f` shows **0 / 60,000**, with **4 hogs · ~2 busy host threads** below. Linux `chrt -f 80` shows **1,812 / 60,000**, with **12 hogs · 12 busy host threads** below. | With CPU hogs running, QNX at FIFO priority 60 had zero overruns. Linux at FIFO priority 80 had 1,812. |
| 0:25–0:36 | Keep the split screen. Show only max wake lateness and overruns per 60,000 on each card. QNX **max 0.28 ms · 0 / 60,000 overruns**. Linux **max 12.62 ms · 1,812 / 60,000 overruns**. | Linux's hogs kept all twelve host threads busy, allowing Hyper-V to preempt WSL2's virtual CPUs. QNX's hogs kept about two host threads busy. |
| 0:36–0:46 | Show two comparison rows, labeled **Max lateness / overruns**. **CPU hogs · default priority** shows QNX **15.97 ms / 50,268**, Linux **104.2 ms / 1,597**. **2 hogs + disk I/O · RT** shows QNX **2.34 ms / 3** (`dd` defaults), Linux **7.96 ms / 33** (`dd oflag=direct`). | At default priority, QNX logged over fifty thousand overruns. Both overran with disk writes. Linux used direct I/O and QNX used default writes. |
| 0:46–0:58 | Show `lungd` → sample → `ctrl` → next command. Put one **1 ms** label over the path. | The lung sets the pace. Each millisecond, it shares a sample. A QNX pulse wakes the controller to prepare the next command. |
| 0:58–1:10 | Show one native QNX terminal read from `/dev/lung`. Highlight the tick and pressure. | The resource manager exposes a read-only view of the lung. The control loop exchanges samples and commands in shared memory. |
| 1:10–1:22 | Show the two cores and their QNX policies. Use the captured `pidin sched` output for the policy shot. | Runmasks give the control threads their own guest core. FIFO priorities order their work. The AI runs on the other core with a sporadic CPU budget. |
| 1:22–1:30 | Cut to the native QNX fault take. Show the current `aid` PID and send `SIGKILL` to that worker. | Now we kill the AI process on QNX. |
| 1:30–1:42 | Highlight the fault, new PID and first fresh result. Caption the live `aid` recovery with that take's time **[PENDING LIVE AID RESTART]**. Add a separate caption **QNX supervisor test worker · first fresh result in ~350 ms**. | The supervisor starts a new worker. The lung keeps its own clock. In our exit and stall test, a fresh result arrived in about 350 milliseconds. |
| 1:42–1:53 | Show the dashboard pressure, flow and volume at full size. Point to the advisory status. | The operator sees the breath waveforms and the detector's advisory status. |
| 1:53–2:08 | Show **T4 teacher → int8 student → C**. Set **9,272 B** and **0.9108 macro-F1** beside the student. Caption **5,000 held-out synthetic windows**. | We trained a teacher on simulated breaths and distilled it into a small int8 model. It runs in C. |
| 2:08–2:19 | Show the model parity result, then the QNX breath parity result. Caption **3 cases · 12,000 ticks each · zero waveform error · identical breath boundaries**. Native AI job maximum **[PENDING AI JOB TIMING]**. | The C model matched all 32 Python reference vectors. On QNX, the split loop matched the reference breath boundaries in all three cases. |
| 2:19–2:32 | Show **Idle · RT · 60 s at 1 kHz** with **Max lateness / overruns**. QNX `on -p 60f` shows **0.64 ms / 0**. Linux `chrt -f 80` shows **0.43 ms / 0**. Keep the virtualization labels visible. | At idle, Linux had lower wake lateness. Both systems completed the run without an overrun. |
| 2:32–2:40 | End card with BreathGuard, the repository link, and **Simulation only. It is not a medical device.** | Every breath on time, even when the AI fails. |

## Capture commands

Use the T-001 `bg_rt_demo` data for the benchmark slates. In those runs, `on -p 60f` assigned the QNX timer test its FIFO priority. The T-001 timer tests ran without core pinning. T-021 (pending) will move the priority setup into `bg_rt_demo` with `bg_qnx_set_role(BG_LUNG_STEP)`. [T-001 load measurements](measurements.md#t-001-load-comparison-same-desktop-60-s--1-khz-bg_rt_demo-each)

Guest networking and the live `bg_live_demo` dashboard comparison are pending. For those takes, run the demos in turn on the same Windows x86-64 host. Match the source revision, seed and fault schedule. Record vCPU count, memory, acceleration and guest versions with the raw logs. Use stock Linux with its default scheduler. On QNX, `bg_live_demo` pins the loop and hogs to different guest cores. On Linux, `bg_live_demo` leaves placement to the scheduler. [Comparison protocol](architecture-review.md)

### Build and stage

In WSL2 Ubuntu, follow the target setup through the first image build, then stage the project from the repo root. [Target setup](../qnx/README.md)

```bash
qemu-system-x86_64 --version
(source "${QNX_SDP_ROOT:-$HOME/qnx800}/qnxsdp-env.sh" && qcc -V)
git rev-parse HEAD
bash qnx/wsl/qnx_build_bg.sh
```

The image stages the binaries under `/data`. In the guest console, record `pidin info`. T-001 reported `CPU:X86_64 Release:8.0.0 FreeMem:870MB/1023MB` and two processors. Run the parity checks below. [QNX run guide](../qnx/README.md#t-011-plant-and-supervisor)

```sh
cd /data
uname -a
pidin info
./test_nn_student && printf 'Student parity passed\n'
./test_boundary_parity
```

In WSL2 with the QNX VM stopped, record the Linux configuration and build from the same source revision:

```sh
git rev-parse HEAD
uname -a
cat /etc/os-release
cc --version
cmake -S . -B build-linux -DCMAKE_BUILD_TYPE=Release
cmake --build build-linux --target bg_live_demo
```

### A. Split-screen dashboard takes

Start these takes once the recorder can receive telemetry and send fault commands to each guest.

On the recorder, use a POSIX shell with `uv` and Node.js. Run this in one terminal from the repo root and open `http://127.0.0.1:5173`.

```sh
cd dashboard/web
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

In a second recorder terminal at the repo root, enter the active guest's reachable IPv4 address at the prompt. Stop the bridge after the QNX take and repeat this block with the Linux guest address.

```sh
printf 'Active guest IPv4: '
read -r guest_ip
uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
  --udp-port 5005 --cmd-host "$guest_ip" --cmd-port 5006
```

In each guest shell, set `recorder_ip` to the recorder's IPv4 address on the guest network.

```sh
printf 'Recorder IPv4: '
read -r recorder_ip
```

Run the QNX take from `/data`:

```sh
./bg_live_demo --src qnx --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 15 2>qnx-video.log && cat qnx-video.log
```

Run the Linux take from its repo root:

```sh
./build-linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 15 2>linux-video.log && cat linux-video.log
```

Record the active dashboard panel. Click **CPU hog** five seconds into each take. Confirm the active fault state before using the take. Refresh the dashboard before the next guest. Align the recordings on the click and label any split screen **Live dashboard · separate takes**. If showing final counts for these takes, use their terminal `deadline_misses` values. A completed 15-second run schedules 15,000 ticks. Keep any telemetry gaps visible. Preserve both final logs.

### B. Headless telemetry and plot

Stop the dashboard bridge to free UDP port 5005. On the recorder, start this collector before starting each guest demo. Run it once with `qnx`, then with `linux`, and enter the matching guest IPv4 address at the prompt.

```sh
mkdir -p captures
printf 'Source (qnx or linux): '
read -r source
printf 'Active guest IPv4: '
read -r guest_ip
uv run python scripts/capture_telemetry.py --port 5005 --duration 15 \
  --out "captures/$source.jsonl" --summary "captures/$source.json" \
  --fault cpu_hog --fault-host "$guest_ip" --fault-port 5006 --fault-at 5
cat "captures/$source.json"
```

When the collector prints `Listening`, start the matching guest command below. Keep the guest running until the collector sends `clear`. The collector starts from the first packet, requests the fault at five seconds, and clears it at fifteen seconds.

```sh
# QNX guest, /data
./bg_live_demo --src qnx --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 20 2>qnx-headless.log
```

```sh
# Linux guest, repo root
./build-linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 20 2>linux-headless.log
```

Check both summaries for `cpu_hog_started`, then plot the captures from the recorder.

```sh
uv run --with matplotlib python scripts/plot_comparison.py \
  --qnx captures/qnx.jsonl --linux captures/linux.jsonl --out captures/comparison.png
```

Label the plot **Separate headless runs**. Its lateness lines use rolling p99 values reported in packets. Its miss count ends at the last captured packet.

### C. Native QNX process restart

Capture the supervisor regression separately in the QNX console. [T-001 recovery measurements](measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)

```sh
cd /data
sh test_supervisor.sh ./supervisor ./supervisor_worker
```

For the live `aid` shot, stop `bg_live_demo` and start the controller from `/data` in a guest shell.

```sh
./ctrl
```

In a second terminal in the same directory, paste the `./lungd PID CHID` command printed by `ctrl`. In a third terminal, capture a snapshot and start the supervised detector.

```sh
cd /data
cat /dev/lung
./supervisor ./aid /dev/lung > native-ai.log 2>&1 &
supervisor_pid=$!
```

Capture `pidin sched` in this setup before recording the kill. Wait for a line beginning `result generation=1`. Then start the snapshot loop in another terminal and run the kill during the loop.

```sh
for sample in 1 2 3 4 5; do
  cat /dev/lung
  sleep 1
done | tee /tmp/native-lung.log
```

```sh
aid_pid=$(awk '/^spawn generation=1 / {sub(/^pid=/, "", $3); print $3; exit}' native-ai.log)
grep -q '^result generation=1 ' native-ai.log && [ "${aid_pid:-0}" -gt 1 ] && kill -KILL "$aid_pid"
```

Display the recovery once `fault_to_fresh_ms` appears. Stop the supervisor with `TERM`, then stop `lungd` and `ctrl` with Ctrl+C in their terminals.

```sh
grep -E '^fault |^spawn |fault_to_ready_ms=|fault_to_fresh_ms=' native-ai.log
kill -TERM "$supervisor_pid"
wait "$supervisor_pid"
```

Use the supervisor's `fault_to_fresh_ms`, measured from detected failure, for the recovery caption. The snapshots show the plant around the fault. The native `lungd` + `ctrl` valve-command deadline table is pending per-cycle timing. The dashboard's **Kill AI** button simulates an inference pause. Use the native terminal for the process-kill shot. [Native run guide](../qnx/README.md#t-011-plant-and-supervisor)

## Before export

Keep both loaded counts, their denominators, the scheduler and virtualization labels, and the separate-runs caption on screen. Keep the hog counts and busy host thread counts on the CPU-only comparison and the write modes on the disk I/O comparison. Fill the pending live `aid` recovery caption from the native process-kill take and the native AI timing card from full worker-job measurements. [Measurement protocol](architecture-review.md) · [Benchmarks](measurements.md)
