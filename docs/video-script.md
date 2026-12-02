# BreathGuard video script

**Every breath on time, even when the AI fails.**

**Runtime 2:40.** Record at 1080p. Use voice and room tone only. No music. Keep both live panels the same size, with the same axes and units. Keep the AI status and moving waveforms visible through the fault.

## Timeline and shot list

| Time | Shot and edit | Voiceover |
| --- | --- | --- |
| 0:00–0:05 | Open on a live pressure waveform. Show BreathGuard over it. | Every breath on time, even when the AI fails. |
| 0:05–0:10 | Keep the waveform moving. Put the disclaimer on screen. | This is a simulation for research and demonstration. It is not a medical device. |
| 0:10–0:23 | Cut to the live dashboard. Label the panels **QNX 8.0 · QEMU inside WSL2 · 2 virtualization layers** and **Stock Linux · WSL2 · 1 layer**. Show the waveforms and the AI status before the fault. | Both panels show the simulated patient's pressure, flow and volume. Watch the AI status and the traces when we interrupt inference. |
| 0:23–0:35 | Click **Kill AI**. Show the waveforms and AI status through the return to `online`. If needed, replay the brief `restarting` moment in slow motion with a **Slow-motion replay** caption. Caption the fault **Simulated inference pause**. | The dashboard pauses inference. The AI status shows restarting, and the breathing waveforms keep moving. |
| 0:35–0:47 | Cut to **T-001 timer test · separate 60 s runs · 1 kHz**. Keep the virtualization labels. Under **CPU hogs · RT**, show QNX `on -p 60f` **0.28 ms max · 0 / 60,000 overruns · 4 hogs · 2 guest vCPUs · ~2 busy host threads** and Linux `chrt -f 80` **12.62 ms max · 1,812 / 60,000 overruns · 12 hogs · 12 busy host threads**. | In a separate timer test, Linux's hogs kept all twelve host threads busy, allowing Hyper-V to preempt WSL2's virtual CPUs. QNX's hogs kept about two host threads busy. |
| 0:47–1:04 | Show `lungd` → sample → `ctrl` → next command with a **1 ms** label. Cut to a QNX read from `/dev/lung` and highlight the tick and pressure. | The lung sets the pace. Each millisecond, it shares a sample. A QNX pulse wakes the controller to prepare the next valve command. |
| 1:04–1:22 | Show the two cores and their QNX policies. Use the captured `pidin sched` output for the policy shot. | Runmasks give the control threads their own guest core. FIFO priorities order their work. The AI runs on the other core with a sporadic CPU budget. |
| 1:22–1:30 | Cut to the native QNX fault take. Show the current `aid` PID and send `SIGKILL` to that worker. | The AI runs in its own process and can restart independently of the controller. Now we kill it. |
| 1:30–1:42 | Highlight the fault, new PID and first fresh result. Cut to **T-019 · `test_aid.sh` exit 0 · 20.1 ms to READY and fresh result**. | The supervisor starts a new worker. In the recorded QNX detector test, it was ready and returned a fresh result about twenty milliseconds after the detected exit. |
| 1:42–1:56 | Show **T-021 · Same QNX guest · 60,000 ticks per run**. Label RT **`BG_LUNG_STEP` · FIFO 60 · CPU 1 · runmask `0x2`**. Under **Max wake lateness / overruns**, show **4 hogs RT 0.77 ms / 0** and **4 hogs `--no-rt` 15.96 ms / 50,257**. | With the same four hogs on QNX, the timer demo recorded zero overruns at FIFO sixty and over fifty thousand at default priority. |
| 1:56–2:12 | Show **T4 teacher → int8 student → C**. Set **9,272 B** and **0.9108 macro-F1** beside the student. Caption **5,000 held-out synthetic windows**. | We trained a teacher on simulated breaths and distilled it into a small int8 model. It runs in C. |
| 2:12–2:24 | Show the model parity result, then the QNX breath parity result. Caption **3 cases · 12,000 ticks each · zero waveform error · identical breath boundaries**. | The C model matched all thirty-two Python reference vectors. On QNX, the split loop matched the reference breath boundaries in all three cases. |
| 2:24–2:32 | Show the **Idle, RT** and **2 hogs + disk I/O, RT** rows of the T-001 table. Keep **Max wake lateness / overruns per 60,000** and the virtualization labels visible. Label disk writes **QNX `dd` default · Linux `dd oflag=direct`**. | At idle, Linux had lower wake lateness. The disk probes used different write modes. |
| 2:32–2:40 | End card with BreathGuard, the repository link, and **Simulation only. It is not a medical device.** | Every breath on time, even when the AI fails. |

## Capture commands

[T-001 timer comparison table](measurements.md#t-001-load-comparison-same-desktop-60-s--1-khz-bg_rt_demo-each) · [T-021 guest verification (`c89b098`)](measurements.md#t-021-guest-verification-2026-12-02-same-desktop)

The `bg_live_demo` timing reference (`47870c1`, 2026-12-02 at 14:38) ran on the same desktop as the timer tests. QNX used FIFO 60 on guest CPU 1 with priority-5 hogs. Linux used `chrt -f 80` with `SCHED_OTHER` hogs. QEMU had four guest vCPUs and was pinned to four WSL2 CPUs. A stale second instance was stopped. QNX and Linux counted 8 and 0 wakes at least 1 ms late in 10 s at idle, then +12 and +26 over 30 s with CPU hogs (rolling p99 about 0.55–0.85 ms and 0.1 ms, respectively). The live timing gap largely disappeared with both loops at real-time priority. QNX's idle misses point to nested virtualization as a likely major source of noise. [Live measurements](measurements.md#live-split-screen-dashboard)

Use that configuration for the split screen. Match the source revision and seed. Save the run length, tick and hog counts for each side, processor counts, memory, acceleration and guest versions with the logs. [Four-vCPU setup](../qnx/README.md#live-dashboard-setup)

### Build and stage

In WSL2 Ubuntu, follow the target setup through the first image build, then stage the project from the repo root. The live fault take needs `colab/export/student_v1.h` and the default `BG_LIVE_USE_STUDENT=ON` on both builds. [Target setup](../qnx/README.md)

```bash
qemu-system-x86_64 --version
(source "${QNX_SDP_ROOT:-$HOME/qnx800}/qnxsdp-env.sh" && qcc -V)
git rev-parse HEAD
bash qnx/wsl/qnx_build_bg.sh
```

The image stages the binaries under `/data`. Boot the staged image with the four-vCPU configuration for the live take. In the guest console, record `pidin info`, confirm four processors, and run the parity checks below. [Four-vCPU setup](../qnx/README.md#live-dashboard-setup)

```sh
cd /data
uname -a
pidin info
./test_nn_student && printf 'Student parity passed\n'
./test_boundary_parity
```

In WSL2, record the Linux configuration and build from the same source revision.

```sh
git rev-parse HEAD
uname -a
cat /etc/os-release
cc --version
cmake -S . -B build-linux -DCMAKE_BUILD_TYPE=Release
cmake --build build-linux --target bg_live_demo
```

### A. Split-screen dashboard take

Check that the recorder can receive telemetry and send fault commands to both targets. If the recorder runs in the same WSL2 instance as the Linux demo, use `127.0.0.1` for the Linux command address.

On the recorder, use a POSIX shell with `uv` and Node.js. Run this in one terminal from the repo root and open `http://127.0.0.1:5173`.

```sh
cd dashboard/web
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

In a second recorder terminal at the repo root, start one bridge for both targets. The `--cmd-also` endpoint receives the same fault commands as the primary endpoint.

```sh
printf 'QNX command IPv4: '
read -r qnx_ip
printf 'Linux command IPv4: '
read -r linux_ip
uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
  --udp-port 5005 --cmd-host "$qnx_ip" --cmd-port 5006 --cmd-also "$linux_ip:5007"
```

In each guest shell, set `recorder_ip` to the recorder's IPv4 address on the guest network.

```sh
printf 'Recorder IPv4: '
read -r recorder_ip
```

Start the QNX demo from `/data`.

```sh
./bg_live_demo --src qnx --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5006 --seed 17 2>qnx-video.log
```

Start the Linux demo at FIFO 80 from its repo root and leave both running. Use `47870c1` or a later build that retains the Linux hog scheduling change.

```sh
sudo chrt -f 80 ./build-linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5007 --seed 17 2>linux-video.log
```

Wait for both AI statuses to read `online`, then record and click **Kill AI** once. Check that `restarting` is visible during the roughly 0.4 s inference pause and that the waveforms continue through the return to `online`. Keep the captured counters and any telemetry gaps visible. Stop both demos with Ctrl+C and save their logs. [Fault implementation](../core/src/bg_live_demo.c#L480)

To repeat the timing measurement, use a separate live run. Record the counter changes for 10 s at idle, then click **CPU hog** and record the changes and rolling p99 values for 30 s after the fault appears. Click **Reset faults** before stopping both demos.

### B. Headless telemetry and plot

Stop the dashboard bridge to free UDP port 5005. On the recorder, start this collector before starting each demo. Run it once with `qnx`, then with `linux`. Enter the matching command address and port (QNX 5006, Linux 5007).

```sh
mkdir -p captures
printf 'Source (qnx or linux): '
read -r source
printf 'Demo command IPv4: '
read -r guest_ip
printf 'Demo command port: '
read -r fault_port
uv run python scripts/capture_telemetry.py --port 5005 --duration 15 \
  --out "captures/$source.jsonl" --summary "captures/$source.json" \
  --fault cpu_hog --fault-host "$guest_ip" --fault-port "$fault_port" --fault-at 5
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
sudo chrt -f 80 ./build-linux/bg_live_demo --src linux --host "$recorder_ip" --port 5005 \
  --fault-bind 0.0.0.0 --fault-port 5007 --seed 17 --duration 20 2>linux-headless.log
```

Check both summaries for `cpu_hog_started`, then plot the captures from the recorder.

```sh
uv run --with matplotlib python scripts/plot_comparison.py \
  --qnx captures/qnx.jsonl --linux captures/linux.jsonl --out captures/comparison.png
```

Label the plot **Separate headless runs**. Its lateness lines use rolling p99 values reported in packets. Its miss count ends at the last captured packet.

### C. Native QNX process restart

Capture the detector regression from `/data`. On the QNX 8.0 guest, `test_aid.sh` exited 0 after the fix in `03f31c1`. The exit fault logged `fault_to_ready_ms=20.143` and `fault_to_fresh_ms=20.143`. [T-019 guest verification](measurements.md#t-019-guest-verification-2026-12-02-same-desktop)

```sh
cd /data
sh test_aid.sh ./supervisor ./aid
printf 'test_aid.sh exit %s\n' "$?"
```

The separate `test_supervisor.sh` fault sequence reached READY at 10.0, 139.9 and 150.0 ms and a fresh result at 349.9 ms, all from the first detected fault. [T-001 guest results](measurements.md#t-001--first-qnx-80-target-runs-2026-12-02-windows-desktop)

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

If the native take shows a recovery time, use that take's `fault_to_fresh_ms`, measured from the detected failure. The snapshots show the plant around the fault. Native `lungd` + `ctrl` per-cycle valve-command timing and standalone QNX `aid` inference and full worker-job timing remain unmeasured. [Native run guide](../qnx/README.md#t-011-plant-and-supervisor)

## Before export

On the T-001 slates, keep the overrun counts and denominators, scheduler and virtualization labels, differing CPU loads and disk write modes, and separate-runs caption visible. The matched-load Linux CPU-only rerun is pending. [D-014](decisions.md#d-014--2026-12-02--present-the-loaded-timing-result-with-its-test-conditions)

The T-021 slate shows the two four-hog runs. The separate two-hog disk I/O run at FIFO 60 recorded 0 / 60,000 overruns and 0.24 ms maximum wake lateness. Label the 20.1 ms recovery as the T-019 detector regression. [Benchmarks](measurements.md)
