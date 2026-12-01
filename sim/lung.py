"""BreathGuard reference simulator (v0).

Single-compartment respiratory mechanics with a pressure-control ventilator and a
spontaneously breathing patient. It produces 1 kHz pressure, flow and volume waveforms,
plus per-breath labels for patient-ventilator asynchrony.

Equation of motion (inflation is positive):
    R * Q = (P_aw - PEEP) + P_mus - V / C
    dV/dt = Q

P_mus >= 0 is inspiratory muscle effort. It is negative during active expiration.
This file is the reference implementation: the QNX `lungd` (C) must match it
sample for sample (see tests/).

Not a medical device. Research and demonstration only.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

LABELS = ("normal", "ineffective_effort", "double_trigger", "premature_cycling", "delayed_cycling")


@dataclass
class Patient:
    R: float = 10.0          # airway resistance, cmH2O / (L/s)
    C: float = 0.05          # compliance, L / cmH2O
    rr: float = 18.0         # spontaneous breaths per minute
    pmus_max: float = 6.0    # peak inspiratory muscle pressure, cmH2O
    ti_neural: float = 0.9   # neural inspiratory time, s
    rr_jitter: float = 0.08  # breath-to-breath variability (fraction of the period)
    active_exp: float = 2.0  # expiratory muscle push when the ventilator keeps inflating, cmH2O


@dataclass
class Ventilator:
    peep: float = 5.0            # cmH2O
    p_insp: float = 12.0         # inspiratory pressure above PEEP, cmH2O
    ti: float = 0.9              # set inspiratory time (time cycled), s
    rise: float = 0.1            # pressure rise time, s
    trig_flow: float = 2.0 / 60  # flow trigger threshold, L/s (2 L/min)
    backup_rr: float = 10.0      # apnea backup rate, breaths per minute
    min_te: float = 0.25         # refractory time after cycling, s


@dataclass
class Result:
    t: np.ndarray
    p_aw: np.ndarray
    flow: np.ndarray
    vol: np.ndarray
    pmus: np.ndarray
    vent_phase: np.ndarray                       # 1 = inspiration, 0 = expiration
    breaths: list[dict] = field(default_factory=list)  # one dict per ventilator breath
    efforts: list[dict] = field(default_factory=list)  # one dict per patient effort


def _effort_schedule(p: Patient, duration: float, rng: np.random.Generator) -> list[tuple[float, float]]:
    """Return (onset, neural_end) pairs for each patient effort."""
    period = 60.0 / p.rr
    t, out = rng.uniform(0.2, period), []
    while t < duration:
        ti = p.ti_neural * rng.uniform(0.9, 1.1)
        out.append((t, t + ti))
        t += period * (1 + rng.normal(0, p.rr_jitter))
    return out


def _pmus(t: float, efforts: list[tuple[float, float]], amp: float) -> float:
    """Inspiratory effort: half-sine rise to the peak, then exponential relaxation (0.15 s)."""
    for on, end in efforts:
        if on <= t < end:
            return amp * np.sin(0.5 * np.pi * (t - on) / (end - on))
        if end <= t < end + 0.6:
            return amp * np.exp(-(t - end) / 0.15)
    return 0.0


def simulate(p: Patient, v: Ventilator, duration: float = 30.0, fs: int = 1000,
             seed: int | None = None) -> Result:
    rng = np.random.default_rng(seed)
    n = int(duration * fs)
    dt = 1.0 / fs
    efforts = _effort_schedule(p, duration, rng)

    t = np.arange(n) * dt
    p_aw, flow, vol, pmus, phase = (np.zeros(n) for _ in range(5))
    V = 0.0
    insp, t_cycle, t_start = False, -10.0, -10.0
    breaths: list[dict] = []
    backup_period = 60.0 / v.backup_rr

    for i in range(n):
        ti = t[i]
        pm = _pmus(ti, efforts, p.pmus_max)
        in_neural = any(on <= ti < end for on, end in efforts)
        if insp and not in_neural and pm < 0.2 * p.pmus_max:
            pm -= p.active_exp              # patient pushes against a still-inflating ventilator

        # Ventilator phase logic
        if insp and ti - t_start >= v.ti:
            insp, t_cycle = False, ti
            breaths[-1]["end"] = ti
        elif not insp and ti - t_cycle >= v.min_te:
            triggered = flow[i - 1] > v.trig_flow if i else False
            if triggered or ti - t_start >= backup_period:
                insp, t_start = True, ti
                breaths.append({"start": ti, "end": None, "patient_triggered": bool(triggered)})

        # Pressure target with a linear rise
        if insp:
            target = v.peep + v.p_insp * min(1.0, (ti - t_start) / v.rise)
        else:
            target = v.peep

        Q = ((target - v.peep) + pm - V / p.C) / p.R
        V = max(V + Q * dt, -0.05)

        p_aw[i], flow[i], vol[i], pmus[i], phase[i] = target, Q, V, pm, insp

    if breaths and breaths[-1]["end"] is None:
        breaths[-1]["end"] = duration

    res = Result(t, p_aw, flow, vol, pmus, phase, breaths,
                 [{"onset": on, "end": end} for on, end in efforts])
    label_breaths(res)
    return res


def label_breaths(r: Result, tol_trig: float = 0.35, tol_cycle: float = 0.25) -> None:
    """Assign one asynchrony label per ventilator breath, plus a list of ineffective efforts.

    - ineffective_effort: a patient effort with no ventilator breath starting within tol_trig of its onset.
      The label is attached to the following ventilator breath.
    - double_trigger: the breath starts shortly after the previous cycle, while the same effort is still active.
    - premature / delayed cycling: the ventilator cycles too early or too late relative to the neural end.
    """
    starts = np.array([b["start"] for b in r.breaths]) if r.breaths else np.array([])
    for b in r.breaths:
        b["label"] = "normal"

    # Match each effort to the first breath that starts near its onset.
    for e in r.efforts:
        k = np.where((starts >= e["onset"] - 0.05) & (starts <= e["onset"] + tol_trig))[0]
        e["matched_breath"] = int(k[0]) if len(k) else None

    for j, b in enumerate(r.breaths):
        eff = next((e for e in r.efforts if e["matched_breath"] == j), None)
        if j > 0:
            prev = r.breaths[j - 1]
            prev_eff = next((e for e in r.efforts if e["matched_breath"] == j - 1), None)
            if prev_eff and b["start"] - prev["end"] < 0.5 and b["start"] < prev_eff["end"] + 0.15:
                b["label"] = "double_trigger"
                continue
        if eff:
            d = b["end"] - eff["end"]
            if d > tol_cycle:
                b["label"] = "delayed_cycling"
            elif d < -tol_cycle:
                b["label"] = "premature_cycling"

    for e in r.efforts:
        if e["matched_breath"] is None:
            nxt = np.where(starts > e["onset"])[0]
            if len(nxt) and r.breaths[nxt[0]]["label"] == "normal":
                r.breaths[nxt[0]]["label"] = "ineffective_effort"


def random_case(rng: np.random.Generator) -> tuple[Patient, Ventilator]:
    """Sample a patient phenotype and ventilator setting.

    Mismatches between the two produce the asynchrony types naturally.
    """
    p = Patient(R=rng.uniform(5, 25), C=rng.uniform(0.02, 0.08), rr=rng.uniform(10, 30),
                pmus_max=rng.uniform(0.5, 12), ti_neural=rng.uniform(0.6, 1.6),
                rr_jitter=rng.uniform(0.02, 0.15), active_exp=rng.uniform(0, 4))
    v = Ventilator(peep=rng.uniform(4, 10), p_insp=rng.uniform(8, 20), ti=rng.uniform(0.6, 1.6),
                   rise=rng.uniform(0.05, 0.2), trig_flow=rng.uniform(1, 5) / 60)
    return p, v


if __name__ == "__main__":
    import collections
    rng = np.random.default_rng(0)
    counts = collections.Counter()
    for _ in range(200):
        p, v = random_case(rng)
        r = simulate(p, v, duration=30, seed=int(rng.integers(1 << 31)))
        counts.update(b["label"] for b in r.breaths)
    print(dict(counts))
