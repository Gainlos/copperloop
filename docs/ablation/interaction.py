"""Exploratory only. Run all eight feature combinations on the THERMO-01S public start."""

import argparse
import json
from dataclasses import asdict
from itertools import product
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement.ablation import POLICIES, compact, requests, run_arm
from copperloop.placement.calibration import load_public
from copperloop.placement.repair import Policy
from copperloop.placement.study import save
from copperloop.real.sources import DEFAULT_CACHE

HERE = Path(__file__).resolve().parent
KEY = "THERMO-01S"


def trial(problem, folder, first, goals, policy):
    records = [first]

    def measure(plan):
        row = problem.submit(folder / f"{len(records):02}", plan)
        records.append(row)
        return len(records) - 1

    arm = run_arm(problem.view, 0, goals, policy, measure, records)
    steps = [compact(problem.view, r) for r in records[1:]]
    return dict(
        policy=asdict(policy),
        passed=arm["passed"],
        score=arm["score"],
        selected=arm["selected"],
        stop=arm["stop"],
        steps=steps,
        decisions=[s["repair"] for s in arm["attempts"]],
    )


def check(data, case):
    start = case["states"][0]
    if start["source"] != "start" or data["first"] != case["measurements"][start["start"]]:
        raise ValueError("Starting measurement changed")
    results = {Policy(**r["policy"]): r for r in data["combinations"]}
    if (
        set(results) != {Policy(*v) for v in product((True, False), repeat=3)}
        or len(data["combinations"]) != 8
    ):
        raise ValueError("Incomplete factorial design")
    for name, policy in POLICIES.items():
        if policy is None:
            continue
        row = results[policy]
        arm = start["arms"][name]
        expected = [case["measurements"][step["index"]] for step in arm["attempts"]]
        if (
            row["steps"] != expected
            or row["score"] != arm["score"]
            or row["decisions"] != [step["repair"] for step in arm["attempts"]]
        ):
            raise ValueError("Overlapping trial differs from primary experiment")


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    cmd.add_argument("--replay", type=Path)
    args = cmd.parse_args()
    root = workspace(args.out)
    doc = json.loads((HERE / "tasks" / f"{KEY}.json").read_bytes())
    problem = load_public(root, args.cache, doc)
    first = problem.submit(root / "initial", problem.task.initial())
    goals = requests(problem.view, first)
    rows = []
    for i, values in enumerate(product((True, False), repeat=3)):
        row = trial(problem, root / f"C{i}", first, goals, Policy(*values))
        print(values, row["score"], flush=True)
        rows.append(row)
    data = dict(case=KEY, exploratory=True, first=compact(problem.view, first), combinations=rows)
    check(data, json.loads((HERE / "summary.json").read_bytes())["cases"][KEY])
    if args.replay and data != json.loads(args.replay.read_bytes()):
        raise ValueError("Interaction replay mismatch")
    save(root / "interaction.json", data)


if __name__ == "__main__":
    main()
