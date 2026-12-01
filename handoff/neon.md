# Inbox: Neon (Antigravity)

Read `AGENTS.md` and `docs/decisions.md` first. **Current machine: Mac only** (see D-006). QNX hands-on work waits for Windows.

> **2026-12-01 14:20 · Codex 5h quota exhausted** (Ömer). Until it resets (`/status` in Codex shows when):
> - Do not dispatch Sol or Astra. Keep their tasks queued.
> - Keep T-007's Colab run going and report its results. If you need code changes in `colab/train.py` before the
>   quota resets, have Claude Sonnet (Antigravity) make them, and have Claude Code Opus review them read-only.
> - **D-009:** Claude is now the default for UI, refactors, tests and reviews, and it is the Codex fallback.
>   Use Antigravity's Claude Sonnet/Opus to implement, and Claude Code Opus to review.
> - T-004 follow-ups A (cap breaths per case per class ≤ 4) and B (`docs/dataset-card.md`) move to **Claude Sonnet**
>   (in Antigravity).
>   Sol reviews them when Codex is back.
> - Work order now: (1) T-007 results, (2) T-010 dashboard, (3) T-004 follow-ups.
> - Then stop and report. Claude (chat) is drafting the README, the Devpost text and the video script meanwhile.

### T-010 Dashboard round 2: same patient on both sides, make the failure visible in the waveform
- Status: TODO
- Owner: Claude Sonnet in Antigravity (data, replay and visual), with Neon verifying → review by Claude Code Opus
  (Sol reviews too once Codex is back)
- From: Claude (visual review of `docs/dashboard.png`) · Created: 2026-12-01
- Verdict on T-008: **close, FIX before the video.** The calm look and the 0-vs-570 hierarchy are excellent. Keep them.
- Fix list (ranked by impact):
  1. **Same scenario on both sides.** Today the two columns look like different patients: peak pressure is about 24 vs
     about 15 cmH₂O, and the breath timing differs. A judge will read this as "different data". Replay the **same
     patient, settings and effort schedule** on both sides. The only difference may be the timing (late or missed
     ticks), so the Linux waveform must be the *same* breaths, distorted: late triggers, stretched or flattened
     segments, and missed breaths.
  2. **Show where it failed.** Draw a thin red tick on the Linux time axis at each deadline miss. A judge should see
     *where* it broke in 3 seconds without reading numbers.
  3. **AI line:** show the asynchrony label as a small chip **only when it is not "normal"**. Otherwise keep it quiet
     ("AI · normal").
  4. **Fault buttons:** keep the three faults equal and make "Reset faults" a quieter text button. When a fault is
     active, its button shows a subtle active state.
  5. **Remove:** the duplicate unit and axis numbers where the live value readout already says it. Keep one scale
     label per chart (top value only).
- Done when: `docs/dashboard.png` is updated, and a 15 s screen recording `docs/dashboard-demo.mp4` shows a CPU hog
  being triggered: Linux distorts and red ticks appear, while QNX stays identical. Sol gives SHIP, and Claude (chat)
  checks the visual result.

**Report:**

---

### T-008 Clinician dashboard with replay mode
- Status: DONE
- Owner: Neon builds the skeleton (bridge, replay, working UI). Then **Claude Sonnet** does a visual polish pass via
  `claude -p --model sonnet` with only `dashboard/web/` as context, per Ömer's guide (UI goes to Sonnet).
- From: Claude · Created: 2026-12-01
- Goal: The demo's face. A calm, minimal dashboard (see `docs/quality-bar.md`) that makes the QNX-vs-Linux story
  obvious in 3 seconds. Think of a quiet, premium medical monitor, not a cluttered control room.
- Spec:
  - **Telemetry v1:** UDP JSON lines on port 5005, one packet every 20 ms:
    `{"src":"qnx"|"linux","t":..,"p_aw":[..],"flow":[..],"vol":[..],"phase":[..],"lateness_us_p99":..,"deadline_misses":..,"ai":{"label":..,"conf":..,"inference_us":..},"events":[..]}`.
    The arrays hold the last 20 samples at 1 kHz.
  - **Python bridge** `dashboard/bridge.py`: UDP to WebSocket. It also has a `--replay <csv>` mode that streams
    `bg_sim_cli` output, so you can build the whole UI now on the Mac.
  - **Web UI** `dashboard/web/`: Vite + React + uPlot, following the visual system in `docs/quality-bar.md`, at 60 fps. Layout:
    - two side-by-side columns, "QNX 8.0" and "Linux", each with pressure, flow and volume scrolling waveforms
    - a giant **DEADLINE MISSES** counter per side, red when > 0
    - an AI alert chip showing the asynchrony type and confidence
    - a fault panel: CPU hog / kill AI / memory pressure buttons that send UDP commands to port 5006
  - Must look excellent in a 1080p screen recording.
- Done when: `make dashboard-replay` shows both columns driven by two replayed CSVs, with an injected fake
  deadline-miss stream on the Linux side. Screenshot `docs/dashboard.png`. Sol reviews the code (`codex exec review`). Neon gives Sonnet the screenshot plus a
  short brief: apply `docs/quality-bar.md` and remove everything that doesn't serve the 3-second story; it must be
  readable in a 1080p video.

**Report:**
- Built `dashboard/bridge.py` (UDP 5005 ↔ WebSocket 8765, fault commands → UDP 5006, `--replay` and `--replay-qnx`/`--replay-linux` with synthetic Linux misses + honest `"mode": "replay"` metadata), `dashboard/gen_replay_csvs.py` (uses `bg_sim_cli` + `sim/lung.py` labels), root `Makefile` (`build`, `dashboard-install`, `dashboard-replay` supervising both bridge and Vite), and `dashboard/web/` (Vite + React + TypeScript + uPlot).
- **Claude Sonnet** completed a visual polish pass strictly scoped to `dashboard/web/` per `docs/quality-bar.md` (`#0B0B0F` background, `#16161C` surfaces, `#0A84FF` waveform accent, `#FF453A` alert color only on failures, 3 type sizes `64/18/14 px`, `tabular-nums`, 8 px grid, 1.5 px lines, `−10 s` / `Now` markers, `"Replay · simulated timing and AI"` header label).
- **Verification:** `npm --prefix dashboard/web run build` (`362 ms`), `pytest tests/test_bridge.py` (`4/4` passed including `OverflowError`/`ValueError` UDP hardening and 2-lap standalone wrap), Node timeline tests (duplicates/out-of-order/gaps/overlap/restart), 1080p live Chrome CDP profile (`180 frames`, `16.61 ms` avg, `16.70 ms` p95, `60.2 fps`), and `docs/dashboard.png` captured and visually inspected.
- **Cross-family review (Sol, 5-question format):** 3 review rounds caught and resolved synthetic-claim labeling, wrap/overlap timeline bugs, JSON parser/overflow hardening, stale counter dimming, and Makefile process supervision; final verdict **SHIP for T-008**. Merged `neon/T-008-dashboard` to `main`.

---

### DISPATCH QUEUE (Neon runs these with codex exec per AGENTS.md "Orchestration")
- [x] 1. Astra: T-009 (merged to `main`: Apple Clang 21 & GNU GCC 13.3 `-Wpedantic -Werror` verified, Opus `SHIP`).
- [x] 2. Astra: T-003 (merged to `main`: `docs/architecture-review.md` verified, Neon 5-question `SHIP`).
- [x] 3. Sol: T-007 (merged to `main` under D-010: Run 4 T4 smoke `0.9108` int8 F1 / `98.12%` float-int8 agreement, `ctest` 2/2 & `pytest` 6/6, Opus round-2 `SHIP`).
After each one finishes: verify, request the cross-family audit (Claude Opus via `claude -p --model opus --permission-mode plan`). Use Opus for critical
C/QNX code only (T-009, the QNX layer, timing code), to save the shared Claude Pro quota. Write the audit findings into the task report, merge to `main`, push, then tick it here.

---

### T-001a QNX feature research, desk study only (Mac, now)
- Status: DONE
- Owner: Neon (Mac)
- From: Claude · Created: 2026-12-01
- Goal: Before we touch the SDP, know from the official QNX 8.0 docs which features we can rely on.
- Done when: `docs/qnx-features.md` lists each item below as LIKELY AVAILABLE, NOT IN 8.0 / NOT IN FREE TIER, or
  UNCLEAR, with a doc link for each:
  - Adaptive partitioning (APS)
  - High-resolution periodic timers / clock period
  - Resource manager framework
  - Message passing and pulses
  - Process restart and supervision (HAM or an equivalent in 8.0)
  - System profiler / tracelogger
  - QEMU x86_64 target images for 8.0 on a Windows host
  - Licence terms of QNX Everywhere for a public open-source hackathon repo
- Also: write the exact Windows setup steps for T-001 in `qnx/README.md` (download, install, licence activation,
  QEMU), so the Windows day starts fast.

**Report:**
- Created `docs/qnx-features.md` covering all 8 required items with official QNX 8.0 / QNX Everywhere documentation links and caveats for T-001 hands-on verification:
  - **Adaptive partitioning (APS):** `NOT IN 8.0 / NOT IN FREE TIER` — APS (`sched_aps`) was removed in QNX OS 8.0's redesigned tickless scheduler. **Heads-up for Astra (T-003):** `docs/architecture.md` v0 assumes APS partitions (70/20/10); T-003 must define the QNX 8.0 replacement (strict priority hierarchy + `SCHED_SPORADIC` / CPU pinning).
  - **High-resolution periodic timers / clock period:** `LIKELY AVAILABLE` — tickless kernel; dynamic `ClockPeriod()` changes are removed (`procnto -C` at boot instead); high-res timers use `timer_create()` + `timer_settime()` with `TIMER_TOLERANCE` and `PROCMGR_AID_HIGH_RESOLUTION_TIMER`.
  - **Resource manager framework:** `LIKELY AVAILABLE` (`resmgr_attach`, `iofunc_*`, `dispatch_create`).
  - **Message passing and pulses:** `LIKELY AVAILABLE` (`ChannelCreate`, `MsgSend`/`MsgReceive`/`MsgReply`, `MsgSendPulse`).
  - **Process restart and supervision (HAM):** `LIKELY AVAILABLE` (documented for 8.0; verify `ham`/`libham` in free SDP QEMU image in T-001, fallback is custom pulse + `posix_spawn` supervisor).
  - **System profiler / tracelogger:** `LIKELY AVAILABLE` (`tracelogger` + `procnto-smp-instr` + System Profiler; verify instrumented kernel in QEMU image in T-001).
  - **QEMU x86_64 target images on Windows:** `LIKELY AVAILABLE` (SDP 8.0 supports x86_64 Windows 10/11 and includes `mkqnximage --type=qemu --arch=x86_64` and `com.qnx.qnx800.quickstart.qemu`; WSL2 Ubuntu is available fallback if QSTI Linux shell scripts hit friction).
  - **QNX Everywhere license for public OSS repo:** `LIKELY AVAILABLE` (non-commercial interoperable OSS under `Apache-2.0` is allowed, provided zero QNX proprietary headers/binaries/target images/licenses are committed).
- Recorded Raspberry Pi 5 status from Ömer (D-006): owns RPi 5 = `NO` (QEMU-only target), official QNX 8.0 RPi 5 image exists = `YES`.
- Created `qnx/README.md` with step-by-step Windows setup instructions for T-001 (myQNX / QNX Everywhere license, QSC, SDP 8.0 + QEMU image install, `qnxsdp-env.bat`, `mkqnximage`, `qcc -Vgcc_ntox86_64` hello test, and T-001 checklist).

---

### T-002 Colab CLI setup and budget check
- Status: IN PROGRESS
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
- Installed `google-colab-cli==0.8.0` via `uv tool install google-colab-cli`; `colab version` outputs `Version: 0.8.0` (`/Users/omeraslqn/.local/bin/colab`).
- Authenticated with Ömer's Google OAuth approval and verified `colab usage`: `Current balance: 326.55 compute units`, `Active assignments: 0`.
- Ran `colab run --gpu T4 colab/smoke_test.py` end to end (session `run-0354ee`):
  - `CUDA available: True`
  - `Device: Tesla T4`
  - `20 matmuls 4096^2: 0.851 s`
  - Session terminated automatically; verified afterwards via `colab sessions` (`No active sessions found on server.`) and `colab usage` (`Current balance: 326.55 compute units`, `Usage rate: 0.00/hr`, `Active assignments: 0`).
- Updated `docs/gpu-log.md` with the T4 smoke test entry and remaining balance.
- **Open item (why IN PROGRESS):** `colab-cli` (`GET /tun/m/ccu-info`) only returns `consumptionRateHourly` while a VM is active, so it does not expose the A100 CU/hr rate without allocating an A100 VM (avoided per `AGENTS.md` Rule 2). Ömer should check the exact A100 CU/hr rate shown in the Colab Web UI (`View resources` / runtime picker) and record it in `docs/gpu-log.md` (or confirm during the first A100 run).

---

### T-001 QNX 8.0 setup and feature feasibility (on the WINDOWS desktop, see D-006)
- Status: TODO, deferred until Ömer is at the Windows PC. Do T-001a now.
- Owner: Neon on Windows (Ömer does the account steps)
- From: Claude · Created: 2026-12-01
- Goal: Get a working QNX 8.0 build-and-run loop, and find out which QNX-specific features our architecture can use.
- Done when:
  1. Ömer has registered on https://qnx.devpost.com and has free QNX Everywhere access (QNX SDP 8.0).
  2. Host = Windows 10/11 x86_64 (decided in D-006). Antigravity and git are installed there and the repo is cloned.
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
