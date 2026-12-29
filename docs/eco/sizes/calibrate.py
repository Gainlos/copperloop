"""Re-grade the prior host-only feasibility witness on each preselected variant."""

import argparse
import json
from pathlib import Path

from copperloop.board import read_board
from copperloop.eco.paired.orders import Proposal
from copperloop.eco.paired.planner import measure
from copperloop.eco.paired.runner import export
from copperloop.eco.paired.sizes import SIZES
from copperloop.eco.runner import write
from copperloop.real.sources import DEFAULT_CACHE


def calibrate(folder, cache):
    prior = Path(__file__).resolve().parents[1] / "thermo/calibration.json"
    p = Proposal.model_validate(json.loads(prior.read_bytes())["proposal"])
    folder.mkdir(parents=True)
    checks = {}
    for key, order in SIZES.items():
        before, _ = export(folder / key, order, cache)
        trial = measure(read_board(before), before, order, folder / key / "check", p)
        checks[key] = trial
        print(key, trial["failure"] or trial["grade"]["checks"])
    write(folder / "calibration.json", checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="A new directory, separate from solver runs.")
    parser.add_argument("--cache", default=DEFAULT_CACHE, type=Path)
    args = parser.parse_args()
    calibrate(args.folder, args.cache)
