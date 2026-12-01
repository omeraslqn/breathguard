"""Generate two deterministic bg_sim_cli CSV files (and simulator breath labels) for replay mode."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim import lung


def write_case_csv(sim_cli: Path, out_csv: Path, seed: int, duration: int) -> None:
    p, v = lung.random_case(np.random.default_rng(seed))
    ref = lung.simulate(p, v, duration=duration, fs=1000, seed=seed)
    sched_path = out_csv.with_suffix(".efforts.txt")
    sched_path.write_text("".join(f"{e['onset']:.17g} {e['end']:.17g}\n" for e in ref.efforts))
    settings = (
        p.R, p.C, p.pmus_max, p.active_exp,
        v.peep, v.p_insp, v.ti, v.rise, v.trig_flow, v.backup_rr, v.min_te,
    )
    res = subprocess.run(
        [str(sim_cli), str(duration), str(sched_path), *map(str, settings)],
        check=True,
        capture_output=True,
        text=True,
    )
    out_csv.write_text(res.stdout)
    sched_path.unlink(missing_ok=True)
    labels = [{"start": b["start"], "end": b["end"], "label": b["label"]} for b in ref.breaths]
    out_csv.with_suffix(".labels.json").write_text(json.dumps(labels))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate QNX and Linux replay CSVs from bg_sim_cli")
    parser.add_argument("--sim-cli", type=Path, default=ROOT / "build" / "bg_sim_cli")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "build" / "replay")
    parser.add_argument("--duration", type=int, default=30)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_case_csv(args.sim_cli, args.out_dir / "qnx.csv", seed=17, duration=args.duration)
    write_case_csv(args.sim_cli, args.out_dir / "linux.csv", seed=2, duration=args.duration)
    print(f"Generated {args.out_dir / 'qnx.csv'} and {args.out_dir / 'linux.csv'}")


if __name__ == "__main__":
    main()
