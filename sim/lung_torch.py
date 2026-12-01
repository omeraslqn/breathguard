"""Batched PyTorch implementation of the reference lung simulator."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil

import numpy as np
import torch

from .lung import Patient, Result, Ventilator, _effort_schedule, label_breaths


_BLOCK_STEPS = 512
_CHANNELS = 5


@dataclass
class BatchResult:
    t: np.ndarray
    waveforms: np.ndarray  # [case, channel, time], in Result field order
    efforts: list[list[tuple[float, float]]]
    ventilators: Sequence[Ventilator]
    duration: float

    def case(self, index: int) -> Result:
        """Recover one case's events and apply the reference labeling rules."""
        p_aw, flow, vol, pmus, phase = self.waveforms[index]
        changes = np.flatnonzero(phase[1:] != phase[:-1]) + 1
        if phase.size and phase[0]:
            changes = np.insert(changes, 0, 0)
        starts = changes[::2]
        ends = [*self.t[changes[1::2]], self.duration]
        threshold = self.ventilators[index].trig_flow
        breaths = [
            {
                "start": self.t[start],
                "end": end,
                "patient_triggered": bool(start > 0 and flow[start - 1] > threshold),
            }
            for start, end in zip(starts, ends)
        ]
        efforts = [{"onset": on, "end": end} for on, end in self.efforts[index]]
        result = Result(self.t, p_aw, flow, vol, pmus, phase, breaths, efforts)
        label_breaths(result)
        return result


@dataclass(frozen=True)
class _Effort:
    case: int
    on: float
    end: float
    first_tick: int
    end_tick: int
    relax_end_tick: int


def _plan_efforts(t, schedules):
    blocks = [[] for _ in range(ceil(t.size / _BLOCK_STEPS))]
    for index, schedule in enumerate(schedules):
        if not schedule:
            continue
        times = np.asarray(schedule)
        starts = np.searchsorted(t, times[:, 0])
        ends = np.searchsorted(t, times[:, 1])
        relax_ends = np.searchsorted(t, times[:, 1] + 0.6)
        for (on, end), first, stop, relax_stop in zip(times, starts, ends, relax_ends):
            effort = _Effort(index, on, end, first, stop, relax_stop)
            for block in range(min(first, stop) // _BLOCK_STEPS, ceil(relax_stop / _BLOCK_STEPS)):
                blocks[block].append(effort)
    return blocks


def _effort_inputs(t, offset, efforts, amplitude, batch_size):
    muscle = np.zeros((batch_size, _BLOCK_STEPS), dtype=np.float64)
    neural = np.zeros_like(muscle, dtype=np.bool_)
    limit = min(offset + _BLOCK_STEPS, t.size)

    # The reference chooses the first active waveform, including its relaxation
    # tail, while neural inspiration is the union of all active neural intervals.
    for effort in reversed(efforts):
        peak = amplitude[effort.case]
        first = max(offset, effort.first_tick)
        end = min(limit, effort.end_tick)
        if first < end:
            segment = slice(first - offset, end - offset)
            neural[effort.case, segment] = True
            muscle[effort.case, segment] = peak * np.sin(
                0.5 * np.pi * (t[first:end] - effort.on) / (effort.end - effort.on)
            )
        first = max(offset, effort.end_tick)
        end = min(limit, effort.relax_end_tick)
        if first < end:
            muscle[effort.case, first - offset : end - offset] = peak * np.exp(
                -(t[first:end] - effort.end) / 0.15
            )
    return muscle.T, neural.T


@torch.no_grad()
def simulate_batch(
    patients: Sequence[Patient],
    ventilators: Sequence[Ventilator],
    *,
    duration: float = 30.0,
    fs: int = 1000,
    seeds: Sequence[int | None] | None = None,
    device: str | torch.device = "cpu",
    waveform_dtype: type = np.float64,
) -> BatchResult:
    """Step B cases together on the chosen device and return host waveforms.

    The integrator and event decisions use float64. The dataset generator can
    request float32 waveform storage to bound host RAM at B=4096.
    """
    batch_size = len(patients)
    if batch_size == 0 or len(ventilators) != batch_size:
        raise ValueError("patients and ventilators must have the same nonzero length")
    if seeds is None:
        seeds = [None] * batch_size
    if len(seeds) != batch_size:
        raise ValueError("provide one seed per case")
    if waveform_dtype not in (np.float32, np.float64):
        raise ValueError("waveform_dtype must be np.float32 or np.float64")
    if duration < 0 or fs <= 0:
        raise ValueError("duration must be nonnegative and fs must be positive")

    device = torch.device(device)
    dt = 1.0 / fs
    t = np.arange(int(duration * fs)) * dt
    schedules = [
        _effort_schedule(patient, duration, np.random.default_rng(seed))
        for patient, seed in zip(patients, seeds)
    ]
    waveforms = np.empty((batch_size, _CHANNELS, t.size), dtype=waveform_dtype)
    result = BatchResult(t, waveforms, schedules, ventilators, duration)
    if not t.size:
        return result

    amplitude = [p.pmus_max for p in patients]
    effort_blocks = _plan_efforts(t, schedules)

    def tensor(values):
        return torch.tensor(values, dtype=torch.float64, device=device)

    resistance = tensor([p.R for p in patients])
    compliance = tensor([p.C for p in patients])
    push = tensor([p.active_exp for p in patients])
    low_effort = tensor([0.2 * peak for peak in amplitude])
    peep = tensor([v.peep for v in ventilators])
    pressure_above_peep = tensor([v.p_insp for v in ventilators])
    inspiratory_time = tensor([v.ti for v in ventilators])
    rise = tensor([v.rise for v in ventilators])
    trigger_threshold = tensor([v.trig_flow for v in ventilators])
    backup_period = tensor([60.0 / v.backup_rr for v in ventilators])
    refractory_time = tensor([v.min_te for v in ventilators])

    volume = torch.zeros_like(resistance)
    flow = torch.full_like(volume, -torch.inf)
    start = torch.full_like(volume, -10.0)
    cycle = torch.full_like(volume, -10.0)
    insp = torch.zeros_like(volume, dtype=torch.bool)
    time_block = torch.zeros(_BLOCK_STEPS, dtype=volume.dtype, device=device)
    muscle_block = torch.zeros((_BLOCK_STEPS, batch_size), dtype=volume.dtype, device=device)
    neural_block = torch.zeros_like(muscle_block, dtype=torch.bool)
    output = torch.empty(
        (_BLOCK_STEPS, _CHANNELS, batch_size), dtype=volume.dtype, device=device
    )

    def step_block(steps):
        for i in range(steps):
            now = time_block[i]
            muscle = muscle_block[i]
            active_exp = insp & ~neural_block[i] & (muscle < low_effort)
            muscle = torch.where(active_exp, muscle - push, muscle)

            cycle_now = insp & ((now - start) >= inspiratory_time)
            can_start = ~insp & ((now - cycle) >= refractory_time)
            trigger_now = (flow > trigger_threshold) | ((now - start) >= backup_period)
            start_now = can_start & trigger_now
            cycle.copy_(torch.where(cycle_now, now, cycle))
            start.copy_(torch.where(start_now, now, start))
            insp.copy_((insp & ~cycle_now) | start_now)

            ramp = ((now - start) / rise).clamp_max(1.0)
            pressure = torch.where(insp, peep + pressure_above_peep * ramp, peep)
            flow.copy_(((pressure - peep) + muscle - volume / compliance) / resistance)
            volume.copy_((volume + flow * dt).clamp_min(-0.05))
            torch.stack((pressure, flow, volume, muscle, insp), out=output[i])

    graph = None
    if device.type == "cuda":
        # Replay one block on static buffers to avoid launching every 1 kHz
        # step from Python. State advances in place across replays.
        with torch.cuda.device(device):
            warmup = torch.cuda.Stream()
            warmup.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(warmup):
                step_block(_BLOCK_STEPS)
            torch.cuda.current_stream().wait_stream(warmup)
            graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph):
                step_block(_BLOCK_STEPS)
            volume.zero_()
            flow.fill_(-torch.inf)
            start.fill_(-10.0)
            cycle.fill_(-10.0)
            insp.zero_()

    storage_dtype = torch.float32 if waveform_dtype == np.float32 else torch.float64
    for block, efforts in enumerate(effort_blocks):
        offset = block * _BLOCK_STEPS
        times = t[offset : offset + _BLOCK_STEPS]
        steps = times.size
        muscle, neural = _effort_inputs(t, offset, efforts, amplitude, batch_size)
        time_block[:steps].copy_(torch.from_numpy(times))
        muscle_block.copy_(torch.from_numpy(muscle))
        neural_block.copy_(torch.from_numpy(neural))
        if graph is None:
            step_block(steps)
        else:
            graph.replay()

        block_waveforms = output[:steps].permute(2, 1, 0).to(
            dtype=storage_dtype, memory_format=torch.contiguous_format
        )
        waveforms[:, :, offset : offset + steps] = block_waveforms.cpu().numpy()

    return result
