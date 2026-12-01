"""Check retention limits and case-based isolation in written dataset shards."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from colab import make_dataset


@pytest.mark.parametrize("cap_args, cap", [([], 4), (["--max-per-case-class", "2"], 2)])
def test_retention_caps_each_label_in_each_case(tmp_path, monkeypatch, cap_args, cap):
    t = np.arange(4_000) / 1_000
    breaths = [
        {"start": start, "label": label}
        for start in (0.1, *np.linspace(0.5, 1.4, 8))
        for label in make_dataset.LABELS
    ]
    case = SimpleNamespace(breaths=breaths)

    def simulate_batch(patients, vents, **kwargs):
        return SimpleNamespace(
            t=t, waveforms=np.zeros((len(patients), 5, t.size)), case=lambda _: case,
        )

    output = tmp_path / "dataset"
    monkeypatch.setattr(make_dataset, "simulate_batch", simulate_batch)
    monkeypatch.setattr(
        sys, "argv", ["make_dataset.py", "--n", "400", "--device", "cpu",
                      "--batch-size", "11", "--out", str(output), *cap_args],
    )
    make_dataset.main()

    seen_cases = set()
    for split_idx, split in enumerate(make_dataset.SPLITS):
        with np.load(output / f"{split}_0000.npz") as shard:
            cases, labels = shard["case_id"], shard["y"]
            assert json.loads(shard["meta"].item())["max_per_case_class"] == cap
            assert set(cases).isdisjoint(seen_cases)
            assert all(make_dataset.split_for_case(int(case_id)) == split_idx for case_id in cases)
            seen_cases.update(cases)
            np.testing.assert_array_equal(
                np.bincount(labels, minlength=len(make_dataset.LABELS)),
                [64 if split == "train" else 8] * len(make_dataset.LABELS),
            )
            _, counts = np.unique(np.column_stack((cases, labels)), axis=0, return_counts=True)
            assert counts.max() == cap
            assert np.count_nonzero(cases == cases[0]) == cap * len(make_dataset.LABELS)
            assert np.all(shard["breath_idx"] >= len(make_dataset.LABELS))
            assert len(set(zip(cases, shard["breath_idx"]))) == len(cases)


@pytest.mark.parametrize("cap", ["0", "-1"])
def test_cli_rejects_nonpositive_cap(monkeypatch, capsys, cap):
    monkeypatch.setattr(sys, "argv", ["make_dataset.py", "--device", "cpu", "--max-per-case-class", cap])
    with pytest.raises(SystemExit, match="2"):
        make_dataset.main()
    assert "--max-per-case-class must be at least 1" in capsys.readouterr().err
