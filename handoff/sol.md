# Inbox: Sol (Codex CLI, gpt-6.2-sol)

Read `AGENTS.md` and `docs/architecture.md` first.

### T-007 Teacher/student training and int8 export (after T-004)
- Status: IN PROGRESS (T4 smoke verified; awaiting Ömer approval for 1M A100 run)
- Owner: Sol (Codex quota hit before verification; Neon completed T4 smoke, tuning & verification; Opus audits)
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
- **Implementation:** Sol wrote `colab/quantize.py`, `colab/train.py`, and `tests/test_quantize_export.py` before hitting the Codex CLI usage limit prior to running tests. Neon verified the branch against `main` and tuned `colab/train.py` (without changing `docs/model-contract.md`, `core/src/bg_nn.c`, or `colab/quantize.py`) by adding `1.5× LSB` student input jitter, float-preserving activation-range equalization (`equalize`), consistency QAT (`qat_finetune` using fake-quant training with real-int8 validation checkpoint selection via `_validate_qat`), and 2-pass per-layer coordinate percentile calibration (`calibrate`).
- **T4 smoke runs (`--n 50000 --seed 0`, 5,000 test windows, teacher `288,997` params / student `8,373` params):**

| T4 Run | Config | Float Teacher F1 | Float Student F1 | Int8 Student F1 | Float-Int8 Agreement | Elapsed |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Run 1 (baseline) | `--epochs 20` | 0.9662 | 0.8767 | 0.8718 | 96.36% | 149.98 s |
| Run 2 | `--epochs 35 --qat-epochs 15 --lr 0.0025` | 0.9702 | 0.9075 | 0.9041 | 98.26% | 268.49 s |
| **Run 3 (kept)** | `--epochs 35 --qat-epochs 20 --lr 0.0025` | **0.9713** | **0.9101** | **0.9091** | **97.90%** | 844.86 s |

- **Verification:** `python -m pytest tests/test_quantize_export.py tests/test_parity.py tests/test_parity_torch.py` passed (`6 passed, 1 skipped, 20 subtests passed`). After exporting Run 3 to `colab/export/student_v1.h` and `colab/export/metrics.json`, CMake + `ctest --output-on-failure` passed **2/2** (`nn_fixture` + `nn_student` compiling `colab/export/student_v1.h` bit-exactly against `core/src/bg_nn.c` under `-Wall -Wextra -Wpedantic -Werror`).
- **Colab budget & cleanup:** All T4 runs logged in `docs/gpu-log.md`; total T4 spend `0.25` displayed CU (`326.55 -> 326.30 CU`); `colab sessions` verified empty after every run.

**Review (Claude Opus, read-only `claude -p --model opus --permission-mode plan` · 2026-12-01) · Verdict: FIX**
1. **Correctness:** Bit-exact match with `core/src/bg_nn.c` confirmed (verified all 32 exported vectors against `quantize.classify` and `tests/nn_ref.py`, plus `ctest` 2/2). Zero test-split leakage; BN folding and positive equalization scales are valid. Gaps: (a) test float-int8 agreement is `97.90%` (`< 99%`) likely because `calibrate()` re-searches new scales *after* `qat_finetune()` already optimized against `qat_scales`; (b) no C test calls `bg_nn_quantize_input` with the exported `input_scale`.
2. **Simplicity (concrete deletions):** Freeze scales once before QAT (delete `qat_scales` split + post-QAT `fraction` loop / search); in `equalize()`, collect only layer `index`; in `evaluate()`, replace duplicated int8 `parameter_count` with int8 byte size; simplify QAT loss if measurements confirm; remove `INT8_BATCH_SIZE` in favor of `args.batch_size`.
3. **Clarity:** Shorten `colab/train.py`; document tuning constants (`20.0`, `60.0`, `2.0`, `0.015`, `5e-3`/`1e-2`, `1.5 * input_scale`) with brief why-comments; ask Claude to note the dense layer's shared per-tensor scale in `docs/model-contract.md`.
4. **Craft:** Rename `equalize` docstring (activation-range equalization, not cross-layer weight equalization), note round-half-to-even in fake-quant vs round-half-away in C, document edge-case vectors 0–3 in `student_v1.h`, add provenance fields (`seed`, `epochs`, `qat_epochs`, `lr`, split sizes, `git_commit`, `input_scale`, activation scales, calibration agreement) to `metrics.json`.
5. **Action items:** Fix flow (calibrate once -> QAT on frozen scales -> export -> re-measure for `>= 99%` agreement), commit/push `sol/T-007`, add `bg_nn_quantize_input` C test, and add `docs/model-contract.md` note to `handoff/claude.md` (awaiting Ömer's approval for Run 4 T4 / A100 1M run).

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
