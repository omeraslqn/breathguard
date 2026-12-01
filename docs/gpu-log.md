# GPU log

| Date | Who | GPU | Hours | Units | Job |
| --- | --- | --- | --- | --- | --- |
| 2026-12-01 | Neon | Tesla T4 | ~0.01 (~1 min) | < 0.01 (326.55 -> 326.55) | `T-002` smoke test (`colab run --gpu T4 colab/smoke_test.py`) |
| 2026-12-01 | Sol | Tesla T4 | 0.0260 (93.65 s) | ~0.032 estimated at 1.24 CU/h (displayed balance 326.55 → 326.55) | `T-004` CUDA parity and `--n 50000` dataset smoke, B=4096, commit `2fcae9e` |
| 2026-12-01 | Neon | Tesla T4 | ~0.017 (~1 min) | 0.00 (326.55 -> 326.55) | `T-007` failed bundle launch (missing `tests/test_parity_torch.py`), auto-stopped |
| 2026-12-01 | Neon | Tesla T4 | 0.0417 (149.98 s) | ~0.01 displayed (326.55 -> 326.54) | `T-007` smoke run 1 baseline (`--n 50000`, `--epochs 20 --qat-epochs 0` pre-QAT) |
| 2026-12-01 | Neon | Tesla T4 | 0.0746 (268.49 s) | ~0.03 displayed (326.54 -> 326.51) | `T-007` smoke run 2 (input jitter + CLE + consistency QAT `--epochs 35 --qat-epochs 15`) |
| 2026-12-01 | Neon | Tesla T4 | 0.2347 (844.86 s) | ~0.21 displayed (326.51 -> 326.30) | `T-007` smoke run 3 (real int8 QAT checkpointing + 2-pass coord calibration, `--epochs 35 --qat-epochs 20`) |
| 2026-12-01 | Neon | Tesla T4 | 0.1213 (436.50 s) | ~0.08 displayed (326.30 -> 326.22) | `T-007` smoke run 4 (Opus FIX cleanup: pre-QAT frozen scales, simplified QAT loss, `--epochs 35 --qat-epochs 20`) |

## Budget & Rates

- **Remaining balance (2026-12-01, post-T-007 T4 smoke runs):** `326.22 compute units` (`colab usage`: `Usage rate: 0.00/hr`, `Active assignments: 0`; `colab sessions` empty).
- **T4 hourly rate:** Not printed by `colab usage` when idle (`0.00/hr`); the ~1 min `T-002` smoke test did not change the 2-decimal balance (`326.55` before and after).
- **A100 hourly rate:** Not exposed by `colab-cli` (`colab usage` only returns `consumptionRateHourly` for active sessions). Per `AGENTS.md` Rule 2, no A100 VM was allocated during `T-002`. **Pending:** Ömer to check the exact A100 CU/hr rate in the Colab Web UI (`View resources` / runtime selector) or record it on the first A100 run.
- **T-004 billing measurement** used the elapsed time from Colab session readiness to successful stop. The launch-to-stop interval was 97.48 s. The displayed account balance stayed at 326.55 after shutdown. `colab sessions` reported zero active sessions.
