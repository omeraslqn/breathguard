# Judging map — QNX Global Hackathon

Source: https://qnx.devpost.com/ (Judging Criteria, Requirements). Re-check the Rules tab before submitting.

## Criteria → BreathGuard features

| Criterion (official wording, summarized) | What wins it for us | Evidence to show |
| --- | --- | --- |
| **Technological Implementation:** how well it's built and how effectively it uses QNX 8.0; real engineering effort; a non-trivial project that genuinely runs on QNX | Resource manager `/dev/lung`, message-passing pipeline, FIFO priorities plus runmask core pinning, priority inheritance in message passing, `SCHED_SPORADIC` for the AI (no APS in 8.0, see D-007), supervised restart of the AI process, int8 inference in C | Repo, build instructions, `pidin` and `top` screenshots, timing logs |
| **Design:** a complete, coherent product experience, not just a proof of concept | Clinician dashboard: live pressure, flow and volume waveforms, AI alerts, fault-injection buttons, deadline-miss counter | Video and screenshots |
| **Potential Impact:** solves a real problem in a market QNX serves, and shows why a real-time foundation is the right choice | Medical devices are a core QNX market. Measured jitter and deadline misses: Linux vs QNX under the same load | Side-by-side chart, numbers in the README |
| **Innovation & AI Creativity** | A deterministic safety envelope around a non-deterministic AI. Teacher/student distillation from a cloud GPU down to a sub-millisecond on-device model | Architecture diagram, latency histogram |

## Rubric for the independent judge model

Score each criterion 1–10 as a strict Devpost judge who has 5 minutes and 50 other projects to see. For each one, give:

1. The score.
2. The single biggest reason it isn't higher.
3. The cheapest change that would add +2.

Then answer:

- What would bore a judge in the first 30 seconds of the video?
- Which claim looks unproven?
- Where does it look like a "port that just runs"?

Target: at least 8 on every criterion before submission.
