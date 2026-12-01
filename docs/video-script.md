# BreathGuard video script

**Every breath on time, even when the AI fails.**

**Runtime 2:40.** Record at 1080p. Use voice and room tone only. No music. Keep both panels the same size, with the same axes and units. Leave the counters and fault marker visible through the comparison.

## Timeline and shot list

| Time | Shot and edit | Voiceover |
| --- | --- | --- |
| 0:00–0:05 | Open on a live pressure waveform. Show BreathGuard over it. | Every breath on time, even when the AI fails. |
| 0:05–0:10 | Keep the waveform moving. Put the disclaimer on screen. | This is a simulation for research and demonstration. It is not a medical device. |
| 0:10–0:15 | Cut to the split screen. Label left **QNX 8.0** and right **Stock Linux**. Caption both **Separate takes on the same Windows host**. | Same simulated patient. Same control code. One guest at a time. |
| 0:15–0:25 | At 0:15, mark **CPU hog triggered** on both panels. Hold the waveforms and late-wake counts for ten seconds. | We add CPU load. Watch the waveforms and the timing counters. |
| 0:25–0:36 | Hold each take's final count over its panel. Label **Wakes at least 1 ms late / scheduled ticks**. QNX **[PENDING T-001 QNX RUN]**. Stock Linux **[PENDING T-001 QNX RUN]**. | Read the two measured counts and their denominators from the recorded takes. |
| 0:36–0:46 | Show the comparison plot from the separate headless capture. Keep units and the confirmed fault markers visible. | The counter tracks late timer wakes. The chart shows how the count changed after the fault. |
| 0:46–0:58 | Show `lungd` → sample → `ctrl` → next command. Put one **1 ms** label over the path. | The lung sets the pace. Each millisecond, it shares a sample. A QNX pulse wakes the controller to prepare the next command. |
| 0:58–1:10 | Show one native QNX terminal read from `/dev/lung`. Highlight the tick and pressure. | The resource manager exposes a read-only view of the lung. The control loop exchanges samples and commands in shared memory. |
| 1:10–1:22 | Show the two cores and their QNX policies. Use the captured `pidin sched` output for the policy shot. | Runmasks give the control threads their own guest core. FIFO priorities order their work. The AI runs on the other core with a sporadic CPU budget. |
| 1:22–1:30 | Cut to the native QNX fault take. Show the current `aid` PID and send `SIGKILL` to that worker. | Now we kill the AI process on QNX. |
| 1:30–1:42 | Highlight the supervisor's exit, new PID and first fresh result. Keep `/dev/lung` snapshots in view around the fault. Recovery time **[PENDING T-001 QNX RUN]**. | The supervisor starts a new worker. The lung has its own clock. The detector has no valve command to send. |
| 1:42–1:53 | Show the dashboard pressure, flow and volume at full size. Point to the advisory status. | The operator sees the breath waveforms and the detector's advisory status. |
| 1:53–2:08 | Show **T4 teacher → int8 student → C**. Set **9,272 B** and **0.9108 macro-F1** beside the student. Caption **5,000 held-out synthetic windows**. | We trained a teacher on simulated breaths and distilled it into a small int8 model. It runs in C. |
| 2:08–2:19 | Show the parity test result. Add the observed native AI job maximum only when measured **[PENDING T-001 QNX RUN]**. | The C model matched the Python integer reference on all 32 test vectors. We measure the AI job and the control loop separately. |
| 2:19–2:32 | Return to the split screen and measured counts. Keep the host and stock Linux labels visible. | The AI can flag a timing mismatch. The real-time loop is responsible for the next breath. |
| 2:32–2:40 | End card with BreathGuard, the repository link, and **Simulation only. It is not a medical device.** | Every breath on time, even when the AI fails. |

## Capture commands

Use one two-vCPU guest at a time on the Windows x86-64 host. Use the same source revision, memory, acceleration settings, seed, and fault schedule. Keep Linux on its stock kernel and default scheduler. The QNX build pins the loop and hogs to different guest cores. The portable Linux build leaves placement to its scheduler. Record that difference with the guest versions and raw logs. [Comparison protocol](architecture-review.md) · [Target setup](../qnx/README.md)

### Build and stage

In the Windows SDP command prompt, from the repo root, adjust the first path to the installed SDP.

```cmd
call C:\qnx800\qnxsdp-env.bat
ver
qemu-system-x86_64 --version
qcc -V
git rev-parse HEAD
cmake -S . -B build/qnx -G Ninja -DCMAKE_TOOLCHAIN_FILE=qnx/cmake/qnx-x86_64.cmake
cmake --build build/qnx --target bg_live_demo ctrl lungd supervisor aid test_nn_student
```

Copy those six binaries to `/tmp/breathguard` in the QNX guest. Run a guest shell with the abilities listed in the [QNX run guide](../qnx/README.md#t-011-plant-and-supervisor).

```sh
cd /tmp/breathguard
chmod +x bg_live_demo ctrl lungd supervisor aid test_nn_student
uname -a
pidin info
./test_nn_student && printf 'Student parity passed\n'
```

In the stock Linux guest, from the same source revision and the repo root:

```sh
git rev-parse HEAD
uname -a
cat /etc/os-release
cc --version
cmake -S . -B build/linux
cmake --build build/linux --target bg_live_demo
```

### A. Split-screen dashboard takes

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

Run the QNX take from `/tmp/breathguard`:

```sh
./bg_live_demo --src qnx --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 15 2>qnx-video.log && cat qnx-video.log
```

Run the Linux take from its repo root:

```sh
./build/linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 15 2>linux-video.log && cat linux-video.log
```

Record the active dashboard panel. Click **CPU hog** five seconds into each take. Confirm the active fault state before using the take. Refresh the dashboard before the next guest. Align the two recordings on the click and label the split as separate takes. Use the successful runs' terminal `deadline_misses` counts for the final slate. A completed 15-second run schedules 15,000 ticks. Keep any telemetry gaps visible. Preserve both final logs.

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
# QNX guest, /tmp/breathguard
./bg_live_demo --src qnx --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 20 2>qnx-headless.log
```

```sh
# Linux guest, repo root
./build/linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 --duration 20 2>linux-headless.log
```

Check both summaries for `cpu_hog_started`, then plot the captures from the recorder.

```sh
uv run --with matplotlib python scripts/plot_comparison.py \
  --qnx captures/qnx.jsonl --linux captures/linux.jsonl --out captures/comparison.png
```

Label the plot **Separate headless runs**. Its lateness lines use rolling p99 values reported in packets. Its miss count ends at the last captured packet. Use the full dashboard take logs for the split-screen slate.

### C. Native QNX process restart

Stop `bg_live_demo`. In one QNX terminal, from `/tmp/breathguard`, start the controller.

```sh
./ctrl
```

In a second terminal in the same directory, paste the `./lungd PID CHID` command printed by `ctrl`. In a third terminal, capture a snapshot and start the supervised detector.

```sh
cd /tmp/breathguard
cat /dev/lung
./supervisor ./aid /dev/lung > native-ai.log 2>&1 &
supervisor_pid=$!
```

Capture `pidin sched` in this setup before recording the kill. Wait for a line beginning `result generation=1`. Then start the snapshot loop in another terminal and run the kill during the loop.

```sh
for sample in 1 2 3 4 5; do
  cat /dev/lung
  sleep 1
done | tee /tmp/breathguard/native-lung.log
```

```sh
aid_pid=$(awk '/^spawn generation=1 / {sub(/^pid=/, "", $3); print $3; exit}' native-ai.log)
grep -q '^result generation=1 ' native-ai.log && [ "$aid_pid" -gt 1 ] && kill -KILL "$aid_pid"
```

Display the recovery once `fault_to_fresh_ms` appears. Stop the supervisor with `TERM`, then stop `lungd` and `ctrl` with Ctrl+C in their terminals.

```sh
grep -E '^fault |^spawn |fault_to_ready_ms=|fault_to_fresh_ms=' native-ai.log
kill -TERM "$supervisor_pid"
wait "$supervisor_pid"
```

Use the supervisor's `fault_to_fresh_ms`, measured from detected failure, for the recovery caption. The snapshots show the plant around the fault. A full command-deadline count needs per-cycle timing. The dashboard's **Kill AI** button simulates an inference pause. Use the native terminal for the process-kill shot. [Native run guide](../qnx/README.md#t-011-plant-and-supervisor)

## Before export

Replace each pending caption with its matching T-001 measurement. Read the actual counts even if both guests have zero misses or QNX has misses. Keep the run length, baseline, and separate-takes label on screen. The native AI timing card needs a full worker-job measurement. `bg_nn_bench` times classification on fixtures only. [Measurement protocol](architecture-review.md) · [Benchmarks](measurements.md)
