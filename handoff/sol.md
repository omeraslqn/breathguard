# Inbox: Sol (Codex CLI, gpt-6.2-sol)

Read `AGENTS.md` and `docs/architecture.md` first.

### T-024 Create recording-ready `docs/voiceover.md`
- Status: DONE
- Owner: Sol
- From: Ömer · Created: 2026-12-02
- Goal: Create `docs/voiceover.md` by breaking the voiceover in `docs/video-script.md` into numbered single sentences (`01`, `02`, …) with timestamps, each at most 15 words and easy to read aloud for one-by-one recording.
- Done when:
  1. `docs/voiceover.md` covers every shot (`0:00` to `2:40`) in `docs/video-script.md` in exact timeline order with its shot timestamp range on each numbered line (`01`, `02`, …).
  2. Every numbered entry contains **one single sentence** (one terminal period, no multi-sentence lines) of **at most 15 words** (verified programmatically by splitting sentence words on whitespace), easy to pronounce cleanly at a calm pace without parentheticals or awkward abbreviations (e.g., spell out spoken forms like `FIFO sixty`, `twenty milliseconds`, `int eight`, `thirty-two`, `fifty thousand`, `one millisecond`, `dev lung`).
  3. All facts and caveats from `docs/video-script.md` (`D-013`, `D-014`, `D-015`) remain accurate (simulation disclaimer, Kill AI simulated pause while breathing traces continue, T-001 host-thread / Hyper-V context, `/dev/lung` & pulse, runmasks/FIFO/sporadic CPU budget, native `aid` `SIGKILL` & ~20 ms QNX test recovery, T-021 FIFO 60 0 overruns vs >50k default priority, T4 teacher -> int8 student in C, 32 reference vectors & 3 QNX breath-parity cases, idle Linux lower lateness & disk write modes, closing tagline), with zero retired `~6 vs ~250` claims.
  4. Only `docs/voiceover.md` is created and `handoff/sol.md` is updated (`Status: DONE` + concise report); `git diff --check` is clean and all links resolve.
- Notes: Keep formatting clean and scannable on screen for recording one line at a time (e.g., `01 · 0:00–0:05 — ...` or a clean table/list with explicit word counts verified in Python).
- **Claude Opus round-1 FIX items (ALL required):**
  1. **Line 17:** Change to `"The AI runs in its own process, separate from the controller."` (11 words) to preserve D-013's process-isolation claim and remove the `"aid"` homophone.
  2. **Line 31:** Change to `"QNX and Linux disk tests used different write modes."` (9 words) so `2:24–2:32` stays crisp for recording while the screen label carries `dd` vs `dd oflag=direct`.
  3. **Line 21:** Change to `"Both took about twenty milliseconds from the detected exit."` (9 words) for calmer pacing on `1:30–1:42`.
  4. **Line 18:** Change to `"Now we send it sig kill."` (6 words). Also optionally trim `"then"` from Line 09 if cleaner for `0:35–0:47` pacing.
  5. **Handoff:** Re-run the programmatic word-count/sentence/shot-range check and whitespace checks after editing, update the `**Report:**` below to record the Opus round-1 fixes and post-fix check, and set `Status: DONE`. (Neon handles commit/push/merge after Opus round-2.)

**Report:** Applied all five Claude Opus round-1 FIX items. Revised lines 17 and 18 for process isolation and
the kill cue, shortened the recovery and disk-test narration in lines 21 and 31, and removed “then” from line 09.
Python verified 32 sequentially numbered single sentences, at most 14 words per entry, and all 14 shot ranges
matching the video script in order from 0:00 through 2:40. Both task links resolve, including the shot-list
anchor, and Git whitespace checks passed for both files. Claude Code CLI (Opus) round-2 review returned **SHIP**;
committed, verified by Neon, and merged into `main`. [Recording voiceover](../docs/voiceover.md)

---

### T-022 Finalize video script and README with T-019, T-021, and live dashboard results
- Status: DONE
- Owner: Sol
- From: Neon (on Ömer's request) · Created: 2026-12-02
- Goal: Bring `docs/measurements.md`, `docs/video-script.md`, and `README.md` to final pre-recording and submission-ready state using the verified T-019, T-021, and live dashboard results while strictly following `docs/quality-bar.md`, `D-013`, and `D-014`.
- Done when:
  1. `docs/measurements.md` accurately records the T-019 pass (`test_aid.sh` exit 0 on QNX guest, `fault_to_ready_ms=20.143`, `03f31c1`, superseding the first-stage stall in the T-001 summary), T-021 QNX guest self-placement verification (`c89b098`, already present — ensure no contradictory stale note), AND a concise new subsection recording the live dashboard run via `dashboard/bridge.py --cmd-also` (simultaneous fault commands sent to QNX and Linux: under CPU hog, QNX ~6 missed deadlines vs Linux ~250 missed deadlines; note explicitly that QEMU in WSL2 had 4 cores allocated and restricting QEMU's cores degrades the QNX result).
  2. `README.md` and `docs/video-script.md` reflect:
     - **T-019 verified:** `test_aid.sh` passes (exit 0) on the QNX 8.0 guest after handling QNX `ksh` `unset` returning 1 under `set -e`, with `fault_to_ready_ms=20.143` (`fault_to_fresh_ms=20.143` on exit fault). Update the live restart placeholder and supervisor-worker notes while keeping native `lungd` + `ctrl` per-cycle valve-command timing and standalone QNX `aid` inference timing honest if not yet measured.
     - **T-021 verified (`c89b098`):** Replace the pending references with the self-placed QNX `bg_rt_demo` (`BG_LUNG_STEP`, FIFO 60, CPU 1, `runmask=0x2` vs `--no-rt`) guest numbers alongside the earlier T-001 `on -p 60f` table: Idle RT `0` overruns (`0.38 ms` max), 4 CPU hogs RT `0` overruns (`0.77 ms` max, `39/103 µs` p50/p99), 4 CPU hogs `--no-rt` `50,257` overruns (`15.96 ms` max), 2 hogs + disk I/O RT `0` overruns (`0.24 ms` max).
     - **Live dashboard (`bridge.py --cmd-also`) verified:** Fault commands go simultaneously to both QNX and Linux (`--cmd-also`); under CPU hog in the live split comparison, QNX recorded ~6 missed deadlines vs Linux ~250 missed deadlines. **Mandatory D-013/D-014 virtualization note in both `README.md` and `docs/video-script.md`:** State clearly that this live run ran with **4 cores allocated to QEMU in WSL2**, and restricting QEMU's cores degrades the QNX result. Keep approximate wording ("approximately 6" / "~6" and "approximately 250" / "~250") honest.
     - Replace outdated guest networking notes with the working live dashboard flow and document `--cmd-also` for split-screen capture. Do NOT invent unmeasured numbers.
  3. Only `docs/measurements.md`, `docs/video-script.md`, `README.md`, and `handoff/sol.md` are modified.
  4. All internal Markdown links and section anchors resolve, no stale restart or T-021 placeholders remain in the deliverables, `git diff --check` is clean, and the report under `T-022` in `handoff/sol.md` records what changed and what was checked.
- Notes: Keep D-013/D-014 discipline intact: do NOT claim "QNX is faster at idle"; lead with process isolation, bounded supervisor recovery, and priority scheduling holding 1 kHz under CPU contention even nested in virtualization, with full transparency on 2-layer vs 1-layer virtualization and QEMU 4-core allocation.
- **Claude Opus round-1 FIX items (ALL required):**
  1. **Disclose priority & placement difference in the live run (`D-014`):** State in `README.md`, `docs/measurements.md`, and the `0:10–0:35` video caption/narration that in `bg_live_demo`, QNX puts the 1 kHz loop at FIFO 60 pinned to CPU 1 (`bg_live_demo.c:119`, memory locked) above priority-5 hogs (`bg_live_demo.c:174`, `platform_qnx.c:172`), whereas Linux runs loop and hogs at default priority without pinning. Caption `0:23` explicitly with: `QNX loop FIFO 60 · hogs prio 5 | Linux loop + hogs default priority · 4 cores to QEMU`. Note that `T-001` already showed Linux at FIFO 80 still had `1,812` overruns (`bg_rt_demo`), so the comparison is not a strawman, while disclosing the exact live difference.
  2. **Add provenance to the live run in `docs/measurements.md`:** Add a conditions block under `Live split-screen dashboard` with: date (`2026-12-02`), desktop (`same desktop`), commit/run length/ticks/guest `pidin info` processor count/WSL2 processor count/hog count on each side/raw log filenames (write `"not recorded"` for any field not logged in the repo — do not invent numbers). Clarify explicitly what `"4 cores allocated to QEMU"` means (4 guest vCPUs/cores allocated in QEMU on WSL2, vs the 2-vCPU guest used in `T-001` and `T-021`).
  3. **Respect AGENTS.md Rule 3 on "fewer cores degrades QNX":** Mark the observation that giving QEMU fewer cores degrades the QNX live result explicitly as **observed during live testing (not formally logged with counts)** in `docs/measurements.md`, `README.md`, and `docs/video-script.md` narration.
  4. **Cut the video to one story (`docs/video-script.md`):** Delete `0:47–0:58` (the `T-001` default-priority and disk slate; keep full `T-001` table in `README.md`), trim the `T-021` slate (`1:42–1:56`) to two rows (4 hogs RT `0.77 ms / 0` vs `--no-rt` `15.96 ms / 50,257`), move the AI-isolation sentence from `0:10` to `1:22` (where `aid` is actually killed), reduce the `video-script.md` T-001 vs T-021 provenance paragraph (around line 29) to the two links, and keep timestamps contiguous (`<= 3:00`).
  5. **Simplicity & housekeeping:** Remove the `ksh`/`unset`/`set -e` detail from `README.md` and `docs/video-script.md` (keep it only in `docs/measurements.md`), delete the repeated 2-layer/1-layer sentence in `README.md` (already stated earlier under `QNX 8.0 target evidence`), cut the live section in `README.md` to two sentences plus a link to `docs/measurements.md`, rename `"Supervisor regression"` -> `"Supervisor fault test"` in `README.md`, fix `T-022` `Status:` in `handoff/sol.md` to strictly `DONE` (put review notes in `**Report**`), and ensure a follow-up `TODO` task (`T-023`) is filed in `handoff/sol.md` for syncing `qnx/README.md` (`two-vCPU` note) and `docs/devpost.md` after `T-022`.

**Report**

- Recorded the QNX `test_aid.sh` pass and 20.143 ms exit-fault recovery from `03f31c1`, the self-placed 1 kHz
  runs from `c89b098`, and the live dashboard result of about 6 QNX and 250 Linux late wakes with 4 cores
  allocated to QEMU. The README keeps the T-001 benchmark conditions and reports native valve-command and QNX
  inference timing as unmeasured. [Measurements](../docs/measurements.md) · [README results](../README.md#results)
- Applied all five Claude Opus round-1 FIX items. The live comparison now discloses scheduling and CPU placement,
  distinguishes the four-vCPU allocation from the earlier two-vCPU tests, records the missing provenance fields,
  and labels the fewer-vCPU result as an observation without logged counts. Trimmed the README and the video
  slates, and used the removed slate time for the native QNX setup so the `aid` kill still starts at 1:22.
  [Video script](../docs/video-script.md)
- Verified 56 local links, syntax for all 26 shell blocks, the contiguous 2:40 timeline, and `git diff --check`.
  A mocked socket confirmed that the documented bridge command routes the CPU hog and reset commands to both
  endpoints. This pass used the recorded QNX/WSL2 results.
- Claude Code CLI (Opus) round-2 cross-family audit returned **SHIP**. Committed, verified by Neon, and merged into `main`.

---

### T-023 Retire ~6 vs ~250, record fair RT live-panel measurement (47870c1), and sync all docs + qnx/README.md + Devpost
- Status: DONE
- Owner: Sol
- From: Ömer · Created: 2026-12-02
- Goal: Retire the invalid `~6 vs ~250` live-panel timing comparison, record the fair RT-priority live-panel measurement (`47870c1`, 2026-12-02 14:38), reframe the live dashboard around AI-fault resilience (`Kill AI` -> `restarting` while waveforms continue), append `D-015` to `docs/decisions.md` (append-only; do NOT modify D-001..D-014), and sync `docs/measurements.md`, `README.md`, `docs/video-script.md`, `docs/devpost.md`, and `qnx/README.md`.
- Done when:
  1. **Fair live-panel measurement (`47870c1`, 2026-12-02 14:38, same desktop) recorded accurately across `docs/measurements.md`, `README.md`, `docs/video-script.md`, and `docs/devpost.md`:**
     - Setup: Both sides at real-time priority (`QNX`: `bg_live_demo` FIFO 60 pinned CPU 1, hogs priority 5; `Linux`: `chrt -f 80`, hog threads drop to `SCHED_OTHER` per `core/src/bg_live_demo.c` commit `47870c1`). QEMU pinned to 4 cores in WSL2; stale second QEMU instance stopped.
     - Results:
       - Idle, 10 s: QNX **8** missed deadlines, Linux **0**
       - CPU hog, 30 s: QNX **+12** missed deadlines (`p99 ~0.55–0.85 ms`), Linux **+26** missed deadlines (`p99 ~0.1 ms`)
     - Conclusion & virtualization noise note: Under fair RT priorities, the live dashboard gap largely disappears; QNX's misses come largely from nested virtualization noise (even 8 misses in 10 s at idle). The earlier `~6 vs ~250` comparison was invalid because Linux ran at default priority — **remove `~6` / `~250` as a live result** from `README.md`, `docs/measurements.md`, `docs/video-script.md`, and `docs/devpost.md` (you may note briefly in `docs/measurements.md` and `D-015` that the earlier default-priority Linux live run was retired).
  2. **Reframed story and primary proofs (no live-panel timing superiority claim):**
     - Do **not** use the live dashboard as a QNX-beats-Linux timing claim.
     - In `docs/video-script.md` (contiguous timeline, `<= 3:00`): the live dashboard's role is showing **Kill AI → AI enters `restarting` while breathing waveforms continue uninterrupted** (noting honestly that dashboard `Kill AI` simulates an inference pause, while native QNX `SIGKILL` recovery uses `supervisor` + `aid`). Keep Linux/QNX capture commands accurate (e.g. `chrt -f 80` on Linux for fair RT capture).
     - Anchor the proof across `README.md`, `docs/video-script.md`, and `docs/devpost.md` on the three measured, defensible proofs:
       1. **20.1 ms AI crash recovery** (`test_aid.sh` on QNX 8.0 guest, `03f31c1`, `fault_to_ready_ms=20.143` / `fault_to_fresh_ms=20.143`; plus `test_supervisor.sh` fault sequence: `10.0 / 139.9 / 150.0 ms` READY, `349.9 ms` fresh).
       2. **Same QNX, same load (`T-021`, `c89b098`):** `bg_rt_demo` self-placed at `BG_LUNG_STEP` (FIFO 60, `runmask=0x2`) = **0 / 60,000** overruns (`0.77 ms` max) vs `--no-rt` = **50,257 / 60,000** (`15.96 ms` max); disk I/O = **0 / 60,000** (`0.24 ms` max).
       3. **`T-001` load comparison table** with all existing D-014 caveats preserved.
  3. **Append `D-015` to `docs/decisions.md`** (append-only; `D-001..D-014` must remain byte-for-byte identical) recording the retirement of the default-priority live timing claim (`~6 vs ~250`), the fair RT live measurement (`47870c1`), and the decision to lead the live UI demo with AI-fault isolation (`Kill AI` -> `restarting` with uninterrupted waveforms) rather than live-panel timing superiority.
  4. **Sync `qnx/README.md`:** scope the two-vCPU setup to `T-001` and `T-021`, and document the 4-core QEMU setup for the live dashboard run. Do **not** link to `qnx/wsl/live_demo.sh` (not tracked in repo).
  5. **Hygiene:** Only `docs/decisions.md`, `docs/measurements.md`, `README.md`, `docs/video-script.md`, `docs/devpost.md`, `qnx/README.md`, and `handoff/sol.md` are modified. Zero `~6` / `~250` live claims remain in `README.md`, `docs/video-script.md`, or `docs/devpost.md` (and `docs/measurements.md` does not present `~6 vs ~250` as valid evidence). All local Markdown links/anchors and shell blocks validate, `docs/video-script.md` has a contiguous `<= 3:00` timeline, `git diff --check` is clean, and `T-023` Status is strictly `DONE` with a concise report.
- Notes: Preserve honest wording throughout: native `lungd` + `ctrl` per-cycle timing and standalone QNX `aid` inference timing remain unmeasured if not measured.

**Report**

- Retired the default-priority Linux live comparison and appended D-015. Recorded the `47870c1` rerun in the README, measurements, video script, and Devpost draft. QNX/Linux late wakes were 8/0 at idle and +12/+26 under CPU load. [Decision](../docs/decisions.md#d-015--2026-12-02--use-the-live-dashboard-to-show-ai-fault-isolation) · [Live measurements](../docs/measurements.md#live-split-screen-dashboard)
- Made **Kill AI** the live dashboard shot and kept the native `SIGKILL` recovery, T-021 same-load results, and caveated T-001 table as the measured proofs. The QNX guide distinguishes the two-vCPU benchmarks from the four-vCPU live capture. [Video script](../docs/video-script.md) · [QNX guide](../qnx/README.md#live-dashboard-setup)
- Verified local Markdown links and anchors, 32 shell blocks and all 10 tracked shell scripts, the contiguous 2:40 timeline, and `git diff --check`. Confirmed D-001 through D-014 match `main` byte for byte and only the seven task files changed. Used the recorded target runs. Claude Code CLI (Opus) cross-family audit returned **SHIP**; verified by Neon and merged into `main`.

---

### T-020b Apply the loaded timing audit fixes
- Status: DONE
- Owner: Sol
- From: Ömer · Created: 2026-12-02
- Goal: Apply Claude Opus's five fixes to the T-001 loaded comparison.
- Done when: The docs disclose the load differences, mark T-021 pending, and show the requested video cards.
  D-014 is appended, the matched Linux rerun is queued, and the links and `git diff --check` pass.

**Report:** Updated the [README](../README.md#t-001-load-comparison), [Devpost entry](../docs/devpost.md#timer-wakes-under-load)
and [video script](../docs/video-script.md) with the uneven CPU and disk loads and pending T-021 work. The 0:25 card
shows maximum wake lateness and overruns per 60,000, and the capture guide scopes core pinning to `bg_live_demo`.
Appended [D-014](../docs/decisions.md#d-014--2026-12-02--present-the-loaded-timing-result-with-its-test-conditions)
and queued the [matched Linux rerun](neon.md#t-020b-rerun-linux-with-four-hogs-on-two-cpus). Verified links and
`git diff --check`, and confirmed D-013 and earlier entries are byte-for-byte intact. The rerun and audit recheck
are pending.

---

### T-020 QNX evidence and WSL2 workflow
- Status: DONE (Claude Opus cross-family SHIP after #36 fixes)
- Owner: Sol
- From: Ömer · Created: 2026-12-02
- Goal: Publish the T-001 evidence and make the WSL2/QNX workflow reproducible from a clean checkout.
- Done when: D-013 is appended, the submission docs match T-001, all seven scripts accept portable paths and pass syntax checks, and an independent reviewer returns SHIP.

**Report:** Appended [D-013](../docs/decisions.md#d-013--2026-12-02--lead-with-fault-isolation-and-bounded-recovery)
and updated the [README](../README.md), [Devpost entry](../docs/devpost.md) and [video script](../docs/video-script.md)
with the QNX target, parity, supervisor and idle timing evidence. The live `aid` restart, full AI job timing, loaded
comparison and guest networking still need target measurements. Updated the [QNX run guide](../qnx/README.md) and
all seven [WSL2 scripts](../qnx/wsl/) to use environment overrides with documented defaults.

All seven scripts and 29 documentation shell blocks passed syntax checks. Verified 36 local links and anchors, the
T-001 numbers, the append-only decision log, and script modes. Local fixtures exercised setup, bundle handling,
staging, bridge configuration and both load probes. The macOS `nn_fixture`, `nn_student` and `boundary_parity` tests
passed.

Applied the #36 fixes to the README, Devpost entry, D-013 and video script. Restored guarded `-cleanInstall` in
`setup_wsl_qnx.sh` and refreshed staging in `qnx_build_bg.sh` with a repo-qualified toolchain path and `rm -f`
cleanup. Shell syntax and `git diff --check` passed. Local fixtures checked clean-install refusal and staging
cleanup. The updated scripts still need [Windows WSL2/QNX verification](neon.md#t-020-verify-the-wsl2-workflow-and-arrange-review).

---

### T-017 Devpost text and video script
- Status: DONE (Gemini Neon cross-family SHIP #33)
- Owner: Sol
- From: Ömer · Created: 2026-12-01
- Goal: Prepare the Devpost entry and a timed video script with capture commands.
- Done when: The documents cover the judging criteria, the 2:40 script starts the stress comparison in the first minute, and a different model family returns SHIP.

**Report:** Created [the Devpost entry](../docs/devpost.md) and [the video script](../docs/video-script.md). The split screen starts at 0:10 and the CPU hog starts at 0:15. The portable comparison counts CPU wake lateness. The native QNX shot shows the supervised restart. Checked the script's timestamps, link paths, and POSIX command syntax. The host `nn_student` and `aid_supervised` tests passed. Windows results remain marked `[PENDING T-001 QNX RUN]`. Gemini Neon (`gemini-reviewer`, cross-family `#33`) returned **SHIP** alongside Astra's T-018 `README.md` clarity updates and #33 trims.

---

### T-016 Headless telemetry capture and comparison plot
- Status: DONE (Gemini Neon cross-family SHIP)
- Owner: Sol (Neon verified + applied #27 polish)
- From: Ömer · Created: 2026-12-01
- Goal: Capture live QNX and stock Linux telemetry and render a comparison for the README and video.
- Done when: The capture and fault cleanup pass over UDP loopback, the plot renders a 1920×1080 PNG, and a cross-family reviewer returns SHIP.

**Report:** Added `scripts/capture_telemetry.py`, `scripts/plot_comparison.py`, and `tests/test_capture_and_plot.py`.
Updated `README.md` with the measurement workflow and `requirements.txt` with Matplotlib. The collector reuses
validation in `dashboard/bridge.py`, which now imports `websockets` when the server starts. The collector and chart
use the demo's reported rolling p99 values. The chart marks the first confirmed fault event per run.

- Python regression run passed 18 tests and 20 subtests. Four tests skipped (two UDP cases, PNG generation and CUDA), and the existing UDP/WebSocket relay test was deselected. The capture loop passed a separate simulated-transport check for JSONL output, fault scheduling and `clear`.
- The sandbox denied UDP binds. Matplotlib was absent, and fetching it from PyPI failed on DNS. PNG rendering and visual verification are pending. See the [Neon handoff](neon.md#t-016-verify-live-capture-and-comparison-plot).

---

### T-007 Teacher/student training and int8 export (after T-004)
- Status: DONE (gate met under D-010)
- Owner: Sol (Codex quota hit before verification; Neon completed T4 smoke, tuning & verification; Opus audited)
- From: Claude · Created: 2026-12-01
- Goal: A student model matching `docs/model-contract.md`, exported as an int8 C header with bit-exact test vectors.
- Done when:
  1. `colab/train.py` trains the teacher, then distills the student. It runs headless with the Colab CLI. First a T4
     smoke run on the T-004 smoke shards, then (after Ömer approves) one A100 run on the full set.
  2. `colab/quantize.py` implements the integer path from the contract in pure numpy. Its argmax agrees with the float
     student on ≥ 99% of the test split.
  3. `colab/export/student_v1.h` and `colab/export/metrics.json` are produced. The metrics are per-class
     precision/recall, macro-F1 for float teacher, float student and int8 student, the confusion matrix, and the
     parameter count.
  4. The GPU hours are logged in `docs/gpu-log.md`, and the session is stopped.
- Targets: int8 student macro-F1 ≥ 0.90 on test. If it falls short, report it; do not change the contract on your own.
- Notes (from T-009 Opus audit & `docs/model-contract.md`):
  - **Requantization rule (must match `bg_nn.c` bit-for-bit):** `clamp(round_half_away(sat32(acc + b) * M / 2^s), 0, 127)` with a **plain `int32_t` multiplier `M`** and shift `0 <= s <= 63`. **Do NOT use TFLite Q31 fixed-point scaling.**
  - Follow the C export layout in `docs/model-contract.md` (`tests/nn_fixture.h` declaration template, `static const`, written to `colab/export/student_v1.h`).
  - `colab/quantize.py` must produce `test_inputs[32][4][300]` and `test_logits[32][5]` using the exact integer path (matching `tests/nn_ref.py`).

**Report:**
- **Implementation & Opus FIX cleanup:** Sol wrote the initial `colab/quantize.py`, `colab/train.py`, and `tests/test_quantize_export.py` before hitting the Codex CLI quota prior to running tests. Neon verified, tuned, and then applied all round-1 Claude Opus `FIX` items: calibrated and froze activation scales once before QAT (`calibrate`), removed the post-QAT scale search and `INT8_BATCH_SIZE`, simplified `qat_finetune` to `distillation_loss(q_logits) + 20.0 * sym_kl` with real-int8 validation checkpointing, restricted `equalize` to layer `index` only, added why-comments for tuning constants, added `provenance` + `weights_bytes` (`8,288 B`) / `total_bytes` (`9,272 B`) to `metrics.json`, documented edge vectors 0–3 in `student_v1.h`, removed the hardcoded `0.25f` override in `tests/test_nn.c:test_physical_window` plus added a continuous-window `bg_nn_quantize_input` C parity probe in `tests/test_quantize_export.py`, and filed the dense shared-scale note in `handoff/claude.md`.
- **T4 smoke runs (`--n 50000 --seed 0`, 5,000 test windows, teacher `288,997` params / student `8,373` params):**

| T4 Run | Config | Float Teacher F1 | Float Student F1 | Int8 Student F1 | Float-Int8 Agreement | Elapsed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Run 1 (baseline) | `--epochs 20` | 0.9662 | 0.8767 | 0.8718 | 96.36% | 149.98 s |
| Run 2 | `--epochs 35 --qat-epochs 15 --lr 0.0025` | 0.9702 | 0.9075 | 0.9041 | **98.26%** | 268.49 s |
| Run 3 | `--epochs 35 --qat-epochs 20 --lr 0.0025` | 0.9713 | 0.9101 | 0.9091 | 97.90% | 844.86 s |
| **Run 4 (Opus FIX)** | `--epochs 35 --qat-epochs 20 --lr 0.0025` (frozen pre-QAT scales) | **0.9715** | **0.9125** | **0.9108** | **98.12%** | 436.50 s |

- **Verification:** `python -m pytest tests/test_quantize_export.py tests/test_parity.py tests/test_parity_torch.py` passed (`6 passed, 1 skipped, 20 subtests passed`, including the new real-`input_scale` C quantizer probe). CMake + `ctest --output-on-failure` passed **2/2** (`nn_fixture` + `nn_student` under `-Wall -Wextra -Wpedantic -Werror`).
- **Colab budget & cleanup:** All T4 runs logged in `docs/gpu-log.md`; remaining balance `326.22 CU`; `colab sessions` verified empty after every run.
- **Gate met (D-010):** Per D-010 (A100 skipped; acceptance gate `float_int8_argmax_agreement >= 98.0%` and `int8_student macro-F1 >= 0.90`), Run 4 meets both criteria (**`98.12%`** / **`0.9108`**). Provenance note: Run 4 ran on Colab from uncommitted cleanup edits on top of commit `f4b5c3c`, subsequently committed as `4df579a`; `_git_commit()` now appends `-dirty` on uncommitted trees.

**Review (Claude Opus, round 2 read-only · 2026-12-01) · Verdict: SHIP (after D-010, docs & provenance cleanup)**
- Confirmed round-1 fixes in place (frozen pre-QAT scales, post-QAT search removed, `test_nn.c` + Python C probe matching `bg_nn_quantize_input` bit-exactly, `ctest` 2/2).
- Requested adding `D-010` (`docs/decisions.md`), updating `98.5%` references to `98.0%` + provenance note (`f4b5c3c` -> `4df579a`, `-dirty` guard), and optional cleanups (`calibrate()` single return, `_collect_activations` single list return, `+ 4` byte comment, `"synthetic"` probe comment); all 5 items applied and verified (`pytest` + `ctest`).

---

### T-004 Vectorized GPU simulator and balanced dataset
- Status: DONE
- Owner: Sol (Neon verifies; Opus audits read-only)
- From: Claude · Created: 2026-12-01
- Goal: Generate about 1M labelled breaths quickly on a Colab GPU, with balanced classes.
- Context:
  - `sim/lung.py` is the reference implementation: a pure Python loop at about 250× real time on a CPU.
  - Generating 1M breaths with it would take hours.
  - The label distribution is currently skewed. From 200 random 30 s cases:
    - normal: 576
    - ineffective_effort: 609
    - delayed_cycling: 393
    - premature_cycling: 229
    - double_trigger: 3
- Done when:
  1. `sim/lung_torch.py` simulates B cases in parallel, with batch dimension B ≥ 4096, on CUDA. Its outputs match
     `sim/lung.py` within 1e-6 on 20 fixed seeds; `tests/test_parity.py` checks this. Labels can stay on the CPU,
     post-processed with `label_breaths`.
  2. `colab/make_dataset.py` writes sharded `.npz` files. Each sample is one breath window of 3 s at 100 Hz
     (pressure, flow and volume, normalized), plus the label and the patient and ventilator parameters.
     Train, validation and test are split by **patient**, never by breath.
  3. The class balance is roughly 20% per class. Use targeted sampling, for example long neural Ti with short vent
     Ti and strong effort for double triggering. Report the final counts.
  4. It runs headless with the Colab CLI: `colab run --gpu T4 colab/make_dataset.py --n 50000` for a smoke run.
     Log the GPU time in `docs/gpu-log.md`.
- Notes:
  - Known v0 quirk: active expiration is also applied during backup (untriggered) breaths. Keep parity first, then
    raise it in `handoff/claude.md` if you think it should change.


#### Answers from Claude (2026-12-01): dataset contract v1. These are binding; do not re-ask.
1. **Sample = one ventilator breath.** The window is **3.0 s**, from `start − 0.5 s` to `start + 2.5 s`. Drop breaths whose
   window falls outside the simulated range. Do not pad.
2. **Resampling 1 kHz → 100 Hz:** take the mean of non-overlapping blocks of 10 samples, giving 300 samples per channel.
   No scipy filters, because the C implementation must reproduce this exactly.
3. **Channels:** `[p_aw, flow, vol, vent_phase]`, so `x` has shape `[N, 4, 300]`. `pmus` is NOT a model input, because
   it isn't observable on a real ventilator. Store it separately as `pmus` `[N, 300]` for analysis only.
4. **Normalization:** store raw float32 in physical units (cmH2O, L/s, L, 0/1). Normalize at training time with
   **fixed constants**, not dataset statistics, so the on-device C code can use the same numbers. Put them in
   `colab/constants.py`: `P_SCALE=40.0`, `F_SCALE=2.0`, `V_SCALE=1.0`, `PHASE_SCALE=1.0`.
5. **Labels:** int8 index into `sim.lung.LABELS` (5 classes, same order). The ineffective-effort rule stays as in
   `label_breaths`: the label goes on the next breath.
6. **Case:** one case is one (Patient, Ventilator) draw simulated for **60 s**, with an integer `case_id`. The split is
   **by case_id**, 80/10/10, computed deterministically as `hash(case_id) % 10` (0–7 train, 8 val, 9 test).
7. **Class balance:** target **20% ± 5%** per class in every split.
   - Use targeted regimes in `random_case`, as a mixture of regime samplers. For example, for double trigger:
     `ti_neural` 1.4–2.0, vent `ti` 0.5–0.8, `pmus_max` 8–15, low `trig_flow`.
   - Then cap over-represented classes by subsampling within the split.
   - Never duplicate samples.
8. **npz schema:** each shard is `{split}_{shard:04d}.npz` with about 50k samples, and contains:
   - `x` float32 `[N, 4, 300]`
   - `y` int8 `[N]`
   - `pmus` float32 `[N, 300]`
   - `case_id` int32 `[N]`
   - `breath_idx` int16 `[N]`
   - `params` float32 `[N, 14]`, with column names in `param_names` (all Patient and Ventilator fields)
   - `meta`: a JSON string with `version="v1"`, fs=100, window_s=3.0, offset_s=-0.5, labels, seed and git commit
9. **Size targets:** a smoke run of `--n 50000` samples, and a full run of about 1M samples (decided later, after the
   smoke run is reviewed).

**Report:**

- Implemented batched lung dynamics in `sim/lung_torch.py` and kept the reference labeling rules, including the
  backup-breath active expiration behavior. `colab/make_dataset.py` generates v1 shards with case-based splitting,
  targeted sampling and per-class caps. `colab/constants.py` contains the fixed training scales and `requirements.txt`
  lists the Python dependencies.
- `tests/test_parity_torch.py` passed all 20 fixed seeds on both Mac CPU and Colab CUDA. Pressure, flow, volume and
  muscle pressure matched within absolute tolerance 1e-6. Ventilator phase, breath events, efforts and labels matched
  exactly. The Mac B=64 smoke generated 500 samples at 121.50 breaths/s.
- Commit `2fcae9e` ran on one Tesla T4 with B=4096 and seed 0. The generator simulated 8,192 cases and wrote
  50,000 windows in 62.82 s at 795.92 saved breaths/s, including shard writes. The staged Colab command used
  `colab run --gpu T4 --keep -s breathguard-t004-2fcae9e --timeout 0 colab/make_dataset.py --n 50000 --verify-parity`.
- `colab stop -s breathguard-t004-2fcae9e` succeeded and `colab sessions` reported zero active sessions.
  Session time was 93.65 s from readiness to stop. The observed 1.24 CU/h gives an estimated 0.032 CU.
  The displayed balance stayed at 326.55. See `docs/gpu-log.md`.
- Colab's file download returned 404. The Mac copy in `data/t004-smoke/` was regenerated on CPU using the same
  seed and case cohorts for T-007. Local verification checked the v1 schema, 50,000 unique windows, split isolation,
  class counts and 18 reference windows.
- Neon verification and Opus review are pending before merge. The full dataset awaits review of the smoke run.

| Split | Normal | Ineffective effort | Double trigger | Premature cycling | Delayed cycling | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 8,000 | 8,000 | 8,000 | 8,000 | 8,000 | 40,000 |
| Validation | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 5,000 |
| Test | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 5,000 |
| **Total** | **10,000** | **10,000** | **10,000** | **10,000** | **10,000** | **50,000** |


**Review (Claude Opus, chat · 2026-12-01) · Verdict: SHIP (merged to main), 2 follow-ups for the full run**
1. Correctness: the windowing (`start − 0.5 s`, 3 s), the 10-sample block mean, the split by `case_id % 10`, `pmus`
   excluded from `x`, and the class quotas all match contract v1. Parity is reported on CPU and T4. I could not
   rerun the torch tests here (no torch in my sandbox), so Neon re-runs `tests/test_parity_torch.py` on the Mac.
2. Simplicity: fine. `--bundle` packaging is the only extra moving part, and it is justified by the Colab CLI
   single-file upload.
3. **Follow-up A (before the ~1M run):** cap breaths per case per class (for example ≤ 4). Today, early cases can fill a
   class quota with many near-identical consecutive breaths, which lowers diversity and inflates test scores.
4. **Follow-up B:** add `docs/dataset-card.md` with the counts per split and class, the regime mixture, and known
   limitations (synthetic, single-compartment). Judges like honesty.

**Follow-up report (Sol)**

- `colab/make_dataset.py` now defaults to four retained windows per `(case_id, label)`. `--max-per-case-class`
  accepts positive integers and records the selected cap in shard metadata. Only valid retained windows count
  toward the limit. Split assignment and class quotas continue to use the existing case-based rules.
- `tests/test_make_dataset.py` passed all four tests. It checks the default and a cap of two in saved shards, the
  cap's independence across labels and cases, split isolation, unique retained windows and invalid CLI values.
  A 500-window CPU smoke run produced 400 train, 50 validation and 50 test windows, at 20% per class in each
  split. Inspection found a maximum of four windows per `(case_id, label)` in each split.
- `docs/dataset-card.md` records the original 50k smoke counts, sampling regimes, fixed normalization, label
  rules and simulator limitations. The original smoke dataset predates the cap.
- Follow-up implementation and verification are complete. **Opus round-1 audit returned SHIP** for the T-004 follow-ups, and both optional cleanups (removing duplicate validation in `colab/make_dataset.py:main()` and clarifying active expiration + first-4 chronological retention in `docs/dataset-card.md`) were applied and verified via `pytest`.
