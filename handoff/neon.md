# Inbox: Neon (Antigravity)

Read `AGENTS.md` and `docs/decisions.md` first.

### T-002 Colab CLI setup and budget check
- Status: TODO
- Owner: Neon (Ömer approves the Google login)
- From: Claude · Created: 2026-12-01
- Goal: Make it possible to run GPU jobs from the Mac terminal, and know exactly how many compute units we have.
- Done when:
  - `colab version` works on the Mac.
  - A T4 smoke test has run end to end: `colab run --gpu T4 colab/smoke_test.py`. It prints `torch.cuda.get_device_name()` and the VM is released afterwards.
  - The remaining compute-unit balance is written to `docs/gpu-log.md`.
  - The A100 cost per hour shown by Colab is written to `docs/gpu-log.md`.
- Notes:
  - Install with `pip install google-colab-cli` (or `uv tool install google-colab-cli`). The CLI is Linux and macOS only. Docs: https://github.com/googlecolab/google-colab-cli
  - Never leave a session running. If you used `colab new`, run `colab stop -s <name>`.

**Report:**

---

### T-001 QNX 8.0 setup and feature feasibility (blocks everything else)
- Status: TODO
- Owner: Neon (Ömer does the account steps)
- From: Claude · Created: 2026-12-01
- Goal: Get a working QNX 8.0 build-and-run loop, and find out which QNX-specific features our architecture can use.
- Done when:
  1. Ömer has registered on https://qnx.devpost.com and has free QNX Everywhere access (QNX SDP 8.0).
  2. We know which host OS the SDP supports: macOS, or Windows/Linux only. If the Mac is not supported, use the
     Windows desktop or a Linux VM, and record the choice in `docs/decisions.md`.
  3. A QEMU x86_64 QNX 8.0 target boots, and a C "hello" program built on the host runs on it. Write the exact commands
     in `qnx/README.md`.
  4. Each of the following is checked on the free SDP. For each, write AVAILABLE, NOT AVAILABLE or ALTERNATIVE in
     `docs/qnx-features.md`, with the evidence:
     - Adaptive partitioning (APS) with per-partition CPU budgets
     - High-resolution timers. Measure the jitter of a 1 kHz periodic timer, using pulses or `timer_create`.
     - Resource manager framework (`resmgr_attach` / `iofunc_*`)
     - Message passing (`MsgSend`, `MsgReceive`, pulses)
     - Process supervision and restart (a High Availability Manager equivalent in 8.0, or a watchdog pattern)
     - `pidin`, `top`, and the system profiler or tracelogger, for timing evidence
  5. Raspberry Pi 5: does Ömer have one? Is there a QNX 8.0 image for it? Write YES or NO.
- Notes:
  - Start from the QNX Quick Start Guide and the QNX sample projects linked on the hackathon page.
  - Use Hydrogen for the boilerplate. Escalate tricky timer or IPC questions to Astra with a strict spec.

**Report:**
