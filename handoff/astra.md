# Inbox: Astra (Codex CLI, gpt-6.2-astra)

Read `AGENTS.md`, `docs/architecture.md` and `docs/decisions.md` first. Astra gets strict specs only. If a spec is
ambiguous, stop and ask in `handoff/claude.md`. Do not guess.

### T-003 Review the real-time architecture and timing budget (read-only)
- Status: TODO (start after T-001 has produced `docs/qnx-features.md`)
- Owner: Astra
- From: Claude · Created: 2026-12-01
- Goal: Find flaws in `docs/architecture.md` before we write any QNX C code.
- Done when: `docs/architecture-review.md` exists and answers each of these:
  1. Is the process split (lung model, control loop, AI detector, supervisor, telemetry) right for QNX? Which
     process must own the 1 kHz clock?
  2. Is message passing safe for the 1 kHz control path, or should the lung state go through shared memory with a
     pulse? Give the latency and priority-inversion reasoning (priority inheritance in QNX).
  3. What is the exact fallback if adaptive partitioning is NOT AVAILABLE? Priorities and budgets, or something else?
  4. What is the worst-case timing budget per control cycle (target: at most 200 µs of work in a 1000 µs period)?
     How do we measure it credibly on QEMU, and what caveats must we disclose?
  5. Is the int8 inference plan for the student model sound? Give a fixed-point scheme and bounded
     execution-time guarantees.
  6. List the top 5 ways the Linux-vs-QNX comparison could be called unfair by a judge, and how we pre-empt each.

**Report:**
