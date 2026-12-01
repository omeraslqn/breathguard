"""Generate balanced BreathGuard v1 shards on CUDA or CPU.

The Colab CLI sends one Python file to a fresh runtime. Use --bundle to stage
a standalone copy of this entry point and its imports, then run
`colab run --gpu T4 colab/make_dataset.py --n 50000` from the staging directory.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import astuple, fields
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import torch


ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from sim.lung import LABELS, Patient, Ventilator, random_case as reference_case
from sim.lung_torch import simulate_batch


SIM_FS = 1000
FS = 100
DURATION = 60.0
WINDOW_S = 3.0
OFFSET_S = -0.5
SHARD_SIZE = 50_000
DEFAULT_MAX_PER_CASE_CLASS = 4
SPLITS = ("train", "val", "test")
LABEL_IDS = {label: index for index, label in enumerate(LABELS)}
PARAM_NAMES = tuple(field.name for cls in (Patient, Ventilator) for field in fields(cls))
SOURCE_FILES = (
    "colab/make_dataset.py",
    "colab/constants.py",
    "sim/lung_torch.py",
    "sim/lung.py",
    "tests/test_parity_torch.py",
)


def random_case(rng: np.random.Generator) -> tuple[Patient, Ventilator]:
    """Draw from a mixture of reference and asynchrony-enriched regimes."""
    patient, vent = reference_case(rng)
    regime = rng.choice(5, p=(0.20, 0.12, 0.44, 0.12, 0.12))
    if regime == 1:  # Ineffective efforts
        patient.pmus_max = rng.uniform(0.5, 2.0)
        vent.trig_flow = rng.uniform(4.0, 5.0) / 60
    elif regime == 2:  # Double triggers
        patient.ti_neural = rng.uniform(1.4, 2.0)
        patient.pmus_max = rng.uniform(8.0, 15.0)
        vent.ti = rng.uniform(0.50, 0.80)
        vent.trig_flow = rng.uniform(1.0, 2.0) / 60
        vent.p_insp = rng.uniform(8.0, 11.0)
    elif regime == 3:  # Premature cycling
        patient.ti_neural = rng.uniform(1.15, 1.65)
        vent.ti = rng.uniform(0.60, 0.82)
    elif regime == 4:  # Delayed cycling
        patient.ti_neural = rng.uniform(0.60, 0.95)
        vent.ti = rng.uniform(1.30, 1.60)
    return patient, vent


def split_for_case(case_id: int) -> int:
    bucket = hash(case_id) % 10
    return 0 if bucket < 8 else bucket - 7


def class_quotas(n: int) -> np.ndarray:
    tenth = n // 10
    split_sizes = (n - 2 * tenth, tenth, tenth)
    quotas = np.zeros((len(SPLITS), len(LABELS)), dtype=np.int64)
    for row, size in zip(quotas, split_sizes):
        base, remainder = divmod(size, len(LABELS))
        row[:] = base
        row[:remainder] += 1
        if size == 0 or np.any((row * 100 < size * 15) | (row * 100 > size * 25)):
            raise ValueError("--n is too small to balance all three splits within 15–25%")
    return quotas


class ShardWriter:
    def __init__(self, directory: Path, split: str, meta: str):
        self.directory = directory
        self.split = split
        self.meta = meta
        self.rows = []
        self.index = 0

    def add(self, window, label, case_id, breath_idx, params):
        self.rows.append((window, label, case_id, breath_idx, params))
        if len(self.rows) == SHARD_SIZE:
            self.flush()

    def flush(self):
        if not self.rows:
            return
        windows, labels, cases, breaths, params = zip(*self.rows)
        data = np.stack(windows)
        path = self.directory / f"{self.split}_{self.index:04d}.npz"
        np.savez(
            path,
            x=data[:, :4, :],
            y=np.asarray(labels, dtype=np.int8),
            pmus=data[:, 4, :],
            case_id=np.asarray(cases, dtype=np.int32),
            breath_idx=np.asarray(breaths, dtype=np.int16),
            params=np.asarray(params, dtype=np.float32),
            param_names=np.asarray(PARAM_NAMES),
            meta=np.asarray(self.meta),
        )
        self.rows.clear()
        self.index += 1


def _git_commit() -> str:
    bundled_commit = os.environ.get("BREATHGUARD_GIT_COMMIT")
    if bundled_commit:
        return bundled_commit
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


def _source_files():
    return {name: (ROOT / name).read_bytes() for name in SOURCE_FILES}


def _metadata(seed: int, max_per_case_class: int) -> str:
    digest = hashlib.sha256()
    for name, content in _source_files().items():
        digest.update(name.encode())
        digest.update(hashlib.sha256(content).digest())
    return json.dumps({
        "version": "v1",
        "fs": FS,
        "window_s": WINDOW_S,
        "offset_s": OFFSET_S,
        "labels": LABELS,
        "seed": seed,
        "max_per_case_class": max_per_case_class,
        "git_commit": _git_commit(),
        "source_sha256": digest.hexdigest(),
    })


def bundle_script(path: Path):
    archive = BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
        for name, content in _source_files().items():
            bundle.writestr(name, content)
    payload = base64.b64encode(archive.getvalue()).decode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as script:
        script.write(f"""# Generated by colab/make_dataset.py --bundle.
import base64
from io import BytesIO
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from zipfile import ZipFile

with TemporaryDirectory() as workspace:
    with ZipFile(BytesIO(base64.b64decode({payload!r}))) as sources:
        sources.extractall(workspace)
    os.environ["BREATHGUARD_GIT_COMMIT"] = {_git_commit()!r}
    runpy.run_path(str(Path(workspace) / "colab" / "make_dataset.py"), run_name="__main__")
""")


def _fill_shards(batch, cases, first_case, quotas, counts, writers, max_per_case_class):
    raw_window = round(WINDOW_S * SIM_FS)
    offset = round(OFFSET_S * SIM_FS)
    block = SIM_FS // FS
    for index, (patient, vent) in enumerate(cases):
        case_id = first_case + index
        split = split_for_case(case_id)
        if np.array_equal(counts[split], quotas[split]):
            continue
        result = batch.case(index)
        params = astuple(patient) + astuple(vent)
        p_aw, flow, vol, pmus, phase = batch.waveforms[index]
        case_counts = [0] * len(LABELS)
        for breath_idx, breath in enumerate(result.breaths):
            label = LABEL_IDS[breath["label"]]
            if (case_counts[label] >= max_per_case_class
                    or counts[split, label] == quotas[split, label]):
                continue
            first = round(breath["start"] * SIM_FS) + offset
            last = first + raw_window
            if first < 0 or last > batch.t.size:
                continue
            channels = (p_aw, flow, vol, phase, pmus)
            window = np.stack([channel[first:last] for channel in channels])
            # A phase transition inside a block yields a fractional mean.
            mean = window.reshape(5, -1, block).mean(axis=2, dtype=np.float64)
            writers[split].add(mean.astype(np.float32), label, case_id, breath_idx, params)
            case_counts[label] += 1
            counts[split, label] += 1


def generate(
    n: int, batch_size: int, seed: int, device: str, output: Path,
    max_per_case_class: int = DEFAULT_MAX_PER_CASE_CLASS,
) -> None:
    if max_per_case_class < 1:
        raise ValueError("--max-per-case-class must be at least 1")
    quotas = class_quotas(n)
    counts = np.zeros_like(quotas)
    rng = np.random.default_rng(seed)
    meta = _metadata(seed, max_per_case_class)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")

    started = perf_counter()
    print(f"Generating {n:,} breaths on {device} with B={batch_size}", flush=True)
    if device == "cuda":
        print(f"GPU {torch.cuda.get_device_name()}", flush=True)
    with TemporaryDirectory(prefix=".breathguard-", dir=output.parent) as staging:
        staging_path = Path(staging)
        writers = [ShardWriter(staging_path, split, meta) for split in SPLITS]
        first_case = 0
        while not np.array_equal(counts, quotas):
            if first_case + batch_size - 1 > np.iinfo(np.int32).max:
                raise RuntimeError("exhausted the v1 int32 case_id range")
            cases = [random_case(rng) for _ in range(batch_size)]
            seeds = rng.integers(0, np.iinfo(np.int64).max, size=batch_size)
            patients, vents = zip(*cases)
            batch = simulate_batch(
                patients, vents, duration=DURATION, fs=SIM_FS, seeds=seeds,
                device=device, waveform_dtype=np.float32,
            )
            _fill_shards(batch, cases, first_case, quotas, counts, writers, max_per_case_class)
            del batch
            first_case += batch_size
            print(f"{first_case:,} cases simulated; {counts.sum():,}/{n:,} breaths kept", flush=True)
        for writer in writers:
            writer.flush()
        staging_path.rename(output)

    elapsed = perf_counter() - started
    for split, row in zip(SPLITS, counts):
        distribution = dict(zip(LABELS, map(int, row)))
        print(f"{split} {json.dumps(distribution)}", flush=True)
    print(f"Saved {n:,} breaths in {elapsed:.2f} s ({n / elapsed:,.2f} breaths/s) to {output}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=1_000_000, help="total number of retained breaths")
    parser.add_argument(
        "--max-per-case-class", type=int, default=DEFAULT_MAX_PER_CASE_CLASS,
        help="maximum breaths kept per case and label (default: %(default)s)",
    )
    parser.add_argument("--batch-size", type=int, help="default 4096 on CUDA or 64 on CPU")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--out", type=Path, default=Path("data/breathguard-v1"))
    parser.add_argument("--bundle", type=Path, help="write a standalone Colab launcher and exit")
    parser.add_argument("--verify-parity", action="store_true", help="run parity tests before generating")
    args = parser.parse_args()
    if args.bundle is not None:
        bundle_script(args.bundle)
        return
    batch_size = args.batch_size
    if batch_size is None:
        batch_size = 4096 if args.device == "cuda" else 64
    if args.seed < 0 or batch_size < 1:
        parser.error("--seed must be nonnegative and --batch-size must be positive")
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("CUDA is unavailable; use --device cpu for local validation")
    if args.verify_parity:
        import unittest

        suite = unittest.TestLoader().discover(
            str(ROOT / "tests"), pattern="test_parity_torch.py"
        )
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
    try:
        generate(args.n, batch_size, args.seed, args.device, args.out, args.max_per_case_class)
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
