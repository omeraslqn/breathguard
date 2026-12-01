# AGENTS.md — BreathGuard team protocol

Every agent reads this file **and `docs/quality-bar.md`** before starting any work in this repo.
Our standard is simple, calm and excellent, with Apple-level care for quality and simplicity. Fewer things, done perfectly.

## Mission

Win the **QNX Global Hackathon** (Devpost, deadline **Dec 15, 2026**, target category **Robotics & Medical**,
also eligible for Grand Prize and "Best use of QNX-specific Technologies").

**BreathGuard** is an AI-assisted ventilator controller for a *simulated* patient. Its claim is simple: even if the AI
crashes, stalls, or the CPU is flooded, the patient never misses a breath. The proof is a split-screen demo
where the same control code runs on Linux (where it misses deadlines) and on QNX 8.0 (where it does not).

> This is a simulation for research and demonstration. It is not a medical device.

## Team

This project follows Ömer's multi-model guide (Antigravity + Codex CLI + Claude Code CLI, with no extra paid credits).
The table below maps that guide onto this project.

| Who | Tool / model | Role in this project | Typical tasks |
| --- | --- | --- | --- |
| **Ömer** (human) | everywhere | Product owner, final say | Approvals, accounts, hardware, video recording |
| **Claude (claude.ai chat)** | Opus 5.5 | Strategist and architect | Architecture, task specs (`handoff/`), milestone reviews, Devpost text, video script. Used sparingly because it shares the Claude Pro quota with Claude Code CLI. |
| **Neon** | Antigravity, Gemini 4 Neon | Day-to-day orchestrator and verifier | Reads the repo, frames tasks for others, runs builds, tests and timing measurements, runs Colab CLI jobs |
| **Hydrogen** | Antigravity, Gemini 4 Hydrogen | Fast executor | Boilerplate, tests, lint and type fixes, plotting scripts |
| **Sol** | Codex CLI, `gpt-6.2-sol` | Daily implementer and reviewer | Python simulator, training scripts, dashboard backend, `git diff` reviews |
| **Astra** | Codex CLI, `gpt-6.2-astra` | Hard real-time and C specialist | QNX control loop, resource manager, IPC, priorities and core pinning, int8 inference in C. Always gets a strict spec first. |
| **Sonnet / Opus** | Antigravity's built-in Claude (implementation) + Claude Code CLI (reviews) | Default UI builder, refactorer and cross-family reviewer; Codex fallback (D-009) | Sonnet: UI, refactors, tests, Sol's tasks when Codex is out. Opus: reviews of all Gemini/Codex output (`--permission-mode plan`), Astra's tasks when Codex is out. |

**Cross-family rule:** nobody grades their own work.
- Code written by a Codex model is audited by Claude Opus.
- Code written by Claude or Gemini is audited by Codex Sol or Astra.
- Neon's verification (build, test and timing) is necessary, but it is not a review.
- The final package is scored against the judging rubric in `docs/judging.md` by a model family that did not write it.
- Every review follows the 5-question format in `docs/quality-bar.md` (correctness, simplicity, clarity, craft,
  verdict) and must list concrete things to **remove**, not only things to add.

## Orchestration (D-008)

Neon is the dispatcher on Ömer's machine. For a task owned by Sol or Astra, Neon:

1. Creates a worktree for the task:
   `git worktree add ../breathguard-worktrees/<agent>-<task> -b <agent>/<task> main`
2. Runs the model non-interactively in that worktree:
   `codex exec --full-auto -m gpt-6.2-<sol|astra> -C ../breathguard-worktrees/<agent>-<task> "Read AGENTS.md, then do <task> in handoff/<agent>.md. Write your report under the task, commit and push your branch."`
3. Verifies the result itself (build, tests, timing), then asks for the cross-family review.
4. Merges to `main` only when both pass, and records the merge in the task report.
5. Never runs two agents in the same working directory.

## How we communicate

All communication happens **in this repo**, so everything is traceable.

- `handoff/<agent>.md` is each agent's inbox. New tasks are added at the top.
- When you finish a task:
  1. Write a short report under the task: what you did, the files you changed, the results, and any open questions.
  2. Set the task's status to `DONE` or `BLOCKED`.
  3. If someone else needs to act, add a task to their inbox.
- `docs/decisions.md` is an append-only decision log. Never edit or delete past entries. To reverse a decision, add a new one.
- `docs/judging.md` maps every feature to a judging criterion. If a feature doesn't map, question it.

### Task card format

```
### T-XXX <title>
- Status: TODO | IN PROGRESS | DONE | BLOCKED
- Owner: <agent>
- From: <agent> · Created: YYYY-MM-DD
- Goal: <one sentence>
- Done when: <testable acceptance criteria>
- Notes: <context, links>

**Report:** (filled in by the owner)
```

## Engineering rules

1. **Never commit secrets.** No API keys, tokens, passwords, or `.env` files. Use `.env.example` instead.
2. **Colab:** always run `colab stop -s <name>` when a job ends, because idle VMs burn compute units. Prototype on a
   T4 and use an A100 only for final training runs. Log every GPU job (GPU type, hours, units) in `docs/gpu-log.md`.
3. **Real-time code (`qnx/`)** is written in C11. The control loop must not allocate memory, block on I/O, or log
   synchronously. Every timing claim must come from a measurement script, not from an estimate.
4. **Python (`sim/`, `colab/`)** targets Python 3.11+ and uses numpy and pytorch. Scripts must run headless.
5. **Keep each change small and working.** Every commit should leave `main` buildable. Use branches named
   `<agent>/<task-id>-short-name`, for example `neon/T-001-qnx-setup`.
6. **Be honest.** The Linux comparison uses stock Linux, and we say so. We never fake a demo.
7. **The repo stays private** until submission day. It is made public with an Apache-2.0 license, as Devpost requires.

## Definition of done (submission)

- [ ] Builds and runs on QNX 8.0 (QEMU or Raspberry Pi 5), with exact versions documented
- [ ] Split-screen stress test recorded: QNX misses 0 deadlines, Linux numbers measured
- [ ] AI asynchrony detector runs on QNX inside its time budget
- [ ] Fault injection works: CPU hog, killing the AI process, and automatic restart
- [ ] Clinician dashboard shows live waveforms
- [ ] README, architecture diagram, license, and build instructions are complete
- [ ] Video is under 3:00, the stress-test split screen appears in the first 60 seconds, and it uses no copyrighted music
- [ ] An independent judge pass scores at least 8/10 on every judging criterion
- [ ] Every deliverable has a SHIP verdict from a different model family (see `docs/quality-bar.md`)
