# Inbox: Sol (Codex CLI, gpt-6.2-sol)

Read `AGENTS.md` and `docs/architecture.md` first.

### T-004 Vectorized GPU simulator and balanced dataset
- Status: TODO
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

**Report:**
