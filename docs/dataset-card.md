# BreathGuard v1 dataset card

BreathGuard v1 contains synthetic ventilator-breath windows for research and demonstration. Each case is a 60-second simulation of one sampled patient, ventilator configuration and effort schedule.

## Splits and class balance

The seed-0 T-004 smoke run retained 50,000 windows. These are the recorded counts from the original run, before the per-case cap was added. [T-004 smoke results](../handoff/sol.md#t-004-vectorized-gpu-simulator-and-balanced-dataset)

| Split | Normal | Ineffective effort | Double trigger | Premature cycling | Delayed cycling | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 8,000 | 8,000 | 8,000 | 8,000 | 8,000 | 40,000 |
| Validation | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 5,000 |
| Test | 1,000 | 1,000 | 1,000 | 1,000 | 1,000 | 5,000 |
| **Total** | **10,000** | **10,000** | **10,000** | **10,000** | **10,000** | **50,000** |

`hash(case_id) % 10` assigns buckets 0–7 to train, 8 to validation and 9 to test. All windows from a case stay in one split. Each split targets 20% per class, with an allowed range of 15–25% for integer quotas. By default, the cap keeps the first four valid breaths in time order for each `(case_id, label)`, subject to the split's class quotas. The generator continues sampling until it meets every quota. `--max-per-case-class` sets the cap and shard metadata records it. Each retained window is unique by `(case_id, breath_idx)`. [Dataset generator](../colab/make_dataset.py)

## Sampling regimes

`random_case` starts with a reference draw and then applies one of five regimes. The weights are probabilities for drawing cases. The simulator's labeling rules determine the resulting breath classes. [Dataset generator](../colab/make_dataset.py), [Reference sampler and labeler](../sim/lung.py)

| Regime | Weight | Parameters changed from the reference draw |
| --- | ---: | --- |
| Reference draw | 20% | All patient and ventilator parameters use the reference sampler. |
| Ineffective effort | 12% | Peak effort 0.5–2 cmH₂O and flow threshold 4–5 L/min. |
| Double trigger | 44% | Neural inspiration 1.4–2.0 s, ventilator inspiration 0.50–0.80 s, peak effort 8–15 cmH₂O, flow threshold 1–2 L/min and inspiratory pressure 8–11 cmH₂O above PEEP. |
| Premature cycling | 12% | Neural inspiration 1.15–1.65 s and ventilator inspiration 0.60–0.82 s. |
| Delayed cycling | 12% | Neural inspiration 0.60–0.95 s and ventilator inspiration 1.30–1.60 s. |

## Windows and normalization

A window runs from 0.5 s before ventilator inspiration to 2.5 s after it begins. Windows crossing the simulation boundary are dropped. The generator averages blocks of ten 1 kHz samples to produce 300 samples at 100 Hz. It stores raw float32 channels in the following order. Training divides by the same fixed constants used for on-device preprocessing. [Dataset generator](../colab/make_dataset.py), [Normalization constants](../colab/constants.py)

| Channel | Units | Divisor |
| --- | --- | --- |
| `p_aw` | cmH₂O | `P_SCALE = 40.0` |
| `flow` | L/s | `F_SCALE = 2.0` |
| `vol` | L | `V_SCALE = 1.0` |
| `vent_phase` | Fraction of the block in inspiration | `PHASE_SCALE = 1.0` |

Muscle pressure (`pmus`) is stored separately for analysis. The model inputs are the four channels above.

## Labels

Labels are `int8` indices into `sim.lung.LABELS`. The simulator matches each effort to the first ventilator breath that starts between 0.05 s before and 0.35 s after effort onset. [Reference labeler](../sim/lung.py)

| ID | Label | Rule |
| ---: | --- | --- |
| 0 | `normal` | Default when no other label is assigned. |
| 1 | `ineffective_effort` | For an unmatched effort, label the first ventilator breath starting after the effort onset if that breath is still labeled `normal`. |
| 2 | `double_trigger` | The breath starts less than 0.50 s after the previous breath ends and before 0.15 s past the end of the effort matched to that previous breath. This rule takes precedence over cycling labels. |
| 3 | `premature_cycling` | The breath ends more than 0.25 s before the matched effort's neural inspiration ends. |
| 4 | `delayed_cycling` | The breath ends more than 0.25 s after the matched effort's neural inspiration ends. |

## Known limitations

- The simulator uses a single-compartment resistance–compliance lung with scripted muscle pressure and pressure-controlled ventilation. The dataset contains no clinical recordings. Scores measure performance within this simulator and its labeling rules.
- The reference simulator applies active expiration whenever the ventilator keeps inflating outside neural inspiration and muscle pressure (`pmus`) is below 20% of peak. This can happen after neural inspiration ends during delayed cycling and during backup breaths without a neural effort. It can change the resulting flow and volume, and the dataset preserves the behavior for parity with the reference. [Reference simulator](../sim/lung.py)
- Targeted sampling and class quotas change the prevalence of asynchronies. Windows can overlap within a case, and the original smoke shards predate the per-case cap. [Reference simulator](../sim/lung.py), [Dataset generator](../colab/make_dataset.py)
