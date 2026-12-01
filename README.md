# BreathGuard

**AI-assisted ventilation that never misses a breath, even when the AI does.**

BreathGuard is a ventilator controller for a simulated patient, running on the **QNX 8.0** real-time OS. An on-device
neural network detects patient-ventilator asynchrony. A deterministic real-time core guarantees that every breath is
delivered on time, even while the AI crashes, stalls, or the CPU is flooded. The same code running on stock Linux
cannot make that guarantee, and we measure the difference.

> ⚠️ Research and demonstration project using a simulated patient. **Not a medical device.**

Status: in development for the [QNX Global Hackathon](https://qnx.devpost.com/), Robotics & Medical category.

## Repository map

| Path | Contents |
| --- | --- |
| `AGENTS.md` | Team protocol, read first |
| `docs/` | Architecture, decisions, judging map, measurements |
| `handoff/` | Task inboxes for each agent |
| `sim/` | Python reference lung and ventilator simulator |
| `colab/` | GPU dataset generation and model training (Colab CLI) |
| `qnx/` | Real-time C code for QNX 8.0 |

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
