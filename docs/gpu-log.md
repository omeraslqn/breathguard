# GPU log

| Date | Who | GPU | Hours | Units | Job |
| --- | --- | --- | --- | --- | --- |
| 2026-12-01 | Neon | Tesla T4 | ~0.01 (~1 min) | < 0.01 (326.55 -> 326.55) | `T-002` smoke test (`colab run --gpu T4 colab/smoke_test.py`) |
| 2026-12-01 | Sol | Tesla T4 | 0.0260 (93.65 s) | ~0.032 estimated at 1.24 CU/h (displayed balance 326.55 → 326.55) | `T-004` CUDA parity and `--n 50000` dataset smoke, B=4096, commit `2fcae9e` |

## Budget & Rates

- **Remaining balance (2026-12-01, post-smoke-test):** `326.55 compute units` (`colab usage`: `Usage rate: 0.00/hr`, `Active assignments: 0`).
- **T4 hourly rate:** Not printed by `colab usage` when idle (`0.00/hr`); the ~1 min `T-002` smoke test did not change the 2-decimal balance (`326.55` before and after).
- **A100 hourly rate:** Not exposed by `colab-cli` (`colab usage` only returns `consumptionRateHourly` for active sessions). Per `AGENTS.md` Rule 2, no A100 VM was allocated during `T-002`. **Pending:** Ömer to check the exact A100 CU/hr rate in the Colab Web UI (`View resources` / runtime selector) or record it on the first A100 run.
- **T-004 billing measurement** used the elapsed time from Colab session readiness to successful stop. The launch-to-stop interval was 97.48 s. The displayed account balance stayed at 326.55 after shutdown. `colab sessions` reported zero active sessions.
