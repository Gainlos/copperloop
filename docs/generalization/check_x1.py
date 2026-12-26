"""Reproduce one post-study diagnostic. This file is never loaded by the study."""

import json
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement.board import prepare_board
from copperloop.placement.dataset import Plan, Pose
from copperloop.placement.fixtures import HOLDOUT
from copperloop.placement.runner import Problem
from copperloop.placement.study import save
from copperloop.real.sources import DEFAULT_CACHE


def main():
    task = HOLDOUT["X1"]
    root = workspace(Path("runs"))
    problem = Problem(root, task, *prepare_board(root, DEFAULT_CACHE, task.board))
    trial = Plan(
        placements=[
            Pose(ref="R1", x=115.78, y=108.39, angle=0),
            Pose(ref="R2", x=115.5, y=106.5, angle=0),
            Pose(ref="R6", x=118.22, y=100.91, angle=180),
            Pose(ref="D1", x=115.78, y=101.05, angle=0),
        ]
    )
    row = problem.submit(root / "diagnostic", trial)
    save(root / "diagnostic.json", row)
    print(
        f"Hard constraints {all(row['checks'].values())}, score {row['score']}, pass {row['passed']}"
    )
    expected = json.loads(Path(__file__).with_name("diagnostic.json").read_bytes())
    if json.loads((root / "diagnostic.json").read_bytes()) != expected:
        raise SystemExit("Diagnostic differs from the archived KiCad 10.0.8 measurement")


if __name__ == "__main__":
    main()
