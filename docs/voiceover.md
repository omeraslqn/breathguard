# BreathGuard voiceover

Recorded by Ömer, one file per line (`01.m4a` … `32.m4a`). Plain, spoken English. The end card reuses line 04.
On-screen labels and the shot list are in [video-script.md](video-script.md#timeline-and-shot-list).

## Hook
01 — Imagine a ventilator that uses AI to watch every breath.
02 — Now imagine that AI crashes in the middle of the night.
03 — The patient should never feel it.
04 — This is BreathGuard. Every breath on time, even when the AI fails.
05 — It's a simulation for research, not a medical device.

## Live dashboard
06 — On the left, it runs on QNX. On the right, on standard Linux.
07 — Both are breathing for the same simulated patient.
08 — Now let's break the AI.
09 — The AI goes down, but look at the waves. They keep moving.

## Timer test (T-001)
10 — We also pushed both systems hard, filling every CPU with busy work.
11 — Linux was late about eighteen hundred times in one minute.
12 — QNX wasn't late once.
13 — The setups weren't identical, so every detail is in the README.

## How it works
14 — Here's what happens inside.
15 — A simulated lung sends a new sample every millisecond.
16 — The controller wakes up right away and prepares the next breath.
17 — QNX lets us give the controller its own core and a high priority.
18 — The AI lives on the other core, with a strict time budget.

## Real crash and recovery (T-019)
19 — The AI also runs as a separate program.
20 — So this time, let's really kill it.
21 — A supervisor notices and starts a fresh copy.
22 — It's back in about twenty milliseconds.
23 — And the controller never stopped.

## Priority on QNX (T-021)
24 — Priority really matters here.
25 — Under the same load on QNX, our loop never missed a deadline.
26 — Without priority, it missed over fifty thousand.

## The AI model
27 — The AI started as a bigger model, trained on simulated breaths.
28 — We shrank it into a tiny model, about nine kilobytes, written in C.

## Checks
29 — We tested it carefully. It gives the same answers as the original.
30 — And on QNX, every breath started exactly where it should.

## Close
31 — To be fair, Linux woke up a little faster when nothing else was running.
32 — But when things go wrong, QNX keeps every breath on time.
