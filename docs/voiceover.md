# BreathGuard voiceover

[Video script and on-screen labels](video-script.md#timeline-and-shot-list)

01 · 0:00–0:05 — Every breath on time, even when the AI fails.

02 · 0:05–0:10 — This simulation is for research and demonstration.

03 · 0:05–0:10 — It is not a medical device.

04 · 0:10–0:23 — Both panels show the simulated patient's pressure, flow and volume.

05 · 0:10–0:23 — Watch the AI status and waveforms as we trigger the fault.

06 · 0:23–0:35 — The Kill AI button pauses inference to simulate a fault.

07 · 0:23–0:35 — The AI status shows restarting while the breathing waveforms keep moving.

08 · 0:35–0:47 — In a separate timer test, Linux hogs kept all twelve host threads busy.

09 · 0:35–0:47 — Hyper-V could preempt WSL two's virtual CPUs.

10 · 0:35–0:47 — QNX hogs kept about two host threads busy.

11 · 0:47–1:04 — The lung shares a new sample every millisecond.

12 · 0:47–1:04 — A QNX pulse wakes the controller to prepare the next valve command.

13 · 0:47–1:04 — We can read the current tick and pressure from dev lung.

14 · 1:04–1:22 — Runmasks give the control threads their own guest core.

15 · 1:04–1:22 — FIFO priorities set their execution order.

16 · 1:04–1:22 — The AI runs on the other core with a sporadic CPU budget.

17 · 1:22–1:30 — The AI runs in its own process, separate from the controller.

18 · 1:22–1:30 — Now we send it sig kill.

19 · 1:30–1:42 — The supervisor starts a new worker.

20 · 1:30–1:42 — In the QNX detector test, it reported ready and returned a fresh result.

21 · 1:30–1:42 — Both took about twenty milliseconds from the detected exit.

22 · 1:42–1:56 — On QNX, we ran the timer twice with the same four CPU hogs.

23 · 1:42–1:56 — At FIFO sixty, the timer recorded zero overruns.

24 · 1:42–1:56 — At default priority, it recorded over fifty thousand overruns.

25 · 1:56–2:12 — We trained a teacher on simulated breaths using a T four GPU.

26 · 1:56–2:12 — We distilled it into a small int eight student model.

27 · 1:56–2:12 — The student runs in C.

28 · 2:12–2:24 — The C model matched all thirty-two Python reference vectors.

29 · 2:12–2:24 — On QNX, the split loop matched the reference breath boundaries in all three cases.

30 · 2:24–2:32 — At idle, Linux had lower wake lateness.

31 · 2:24–2:32 — QNX and Linux disk tests used different write modes.

32 · 2:32–2:40 — Every breath on time, even when the AI fails.
