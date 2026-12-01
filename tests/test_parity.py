"""Compare the portable C loop with the unmodified 1 kHz reference."""

import io
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim import lung


@pytest.fixture(scope="module")
def sim_cli(tmp_path_factory):
    build = tmp_path_factory.mktemp("bg-core-build")
    subprocess.run(["cmake", "-S", ROOT, "-B", build], check=True)
    subprocess.run(["cmake", "--build", build, "--target", "bg_sim_cli"], check=True)
    return build / "bg_sim_cli"


@pytest.mark.parametrize(("label", "seed"), [
    ("normal", 17), ("double_trigger", 1), ("delayed_cycling", 2),
])
def test_core_parity(sim_cli, tmp_path, label, seed):
    p, v = lung.random_case(np.random.default_rng(seed))
    duration, fs = 12, 1000
    ref = lung.simulate(p, v, duration=duration, fs=fs, seed=seed)
    assert any(b["label"] == label and b["patient_triggered"] for b in ref.breaths)

    # Transfer the actual schedule used by Python with round-trip precision.
    schedule = tmp_path / "efforts.txt"
    schedule.write_text("".join(f"{e['onset']:.17g} {e['end']:.17g}\n" for e in ref.efforts))
    settings = (p.R, p.C, p.pmus_max, p.active_exp, v.peep, v.p_insp, v.ti,
                v.rise, v.trig_flow, v.backup_rr, v.min_te)
    csv = subprocess.run([sim_cli, str(duration), schedule, *map(str, settings)],
                         check=True, capture_output=True, text=True).stdout
    actual = np.genfromtxt(io.StringIO(csv), delimiter=",", names=True)
    assert actual.dtype.names == ("t", "p_aw", "flow", "vol", "pmus", "phase")
    assert actual.shape == (duration * fs,)
    for name in actual.dtype.names:
        expected = ref.vent_phase if name == "phase" else getattr(ref, name)
        error = np.max(np.abs(actual[name] - expected))
        assert error < 1e-9, f"{label}: {name} max absolute error {error}"

    # Padding includes a backup breath at tick 0 and closes a final open breath at N.
    transitions = np.diff(actual["phase"], prepend=0, append=0)
    for edge, key in ((1, "start"), (-1, "end")):
        expected_indices = [round(b[key] * fs) for b in ref.breaths]
        np.testing.assert_array_equal(np.flatnonzero(transitions == edge), expected_indices)
