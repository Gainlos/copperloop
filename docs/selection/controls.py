"""Post-hoc two-by-two comparison on the 31 public starts, separate from the main result."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from study import inputs, run

from copperloop.benchmark.runner import workspace
from copperloop.placement import selector
from copperloop.placement.repair import FULL, recover
from copperloop.placement.study import save
from copperloop.trial import kicad_version


def choose_only(training, view, goal, history):
    decision = selector.decide(training, view, history)
    plan, trace = recover(view, goal, history, policy=selector.POLICIES[decision["policy"]])
    return plan, dict(**trace, selection=dict(decision, widths=trace["widths"]))


def allocate_only(training, view, goal, history):
    decision = selector.decide(training, view, history)
    widths = selector.allocate(
        FULL,
        decision["features"],
        history[-1]["score"],
        history[0]["score"] if len(history) > 1 else None,
    )
    plan, trace = recover(view, goal, history, policy=FULL, widths=widths)
    return plan, dict(**trace, selection=dict(decision, policy="full", widths=widths))


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--replay", type=Path)
    args = cmd.parse_args()
    root = workspace(args.out)
    archive, tasks, bank = inputs()
    results = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for label, method in [("policy_only", choose_only), ("budget_only", allocate_only)]:
            folder = root / label
            folder.mkdir()
            jobs = []
            for k, t in tasks.items():
                case = archive["cases"][k]
                assert case["states"][0]["source"] == "start"
                jobs.append(
                    pool.submit(
                        run,
                        folder / k,
                        t,
                        dict(case, states=case["states"][:1]),
                        selector.training_for(t["board"], bank),
                        method,
                    )
                )
            results[label] = [j.result()[0] for j in jobs]
            print(label, sum(r["scores"]["adaptive"] >= 75 for r in results[label]), flush=True)
    if args.replay and results != json.loads(args.replay.read_bytes())["controls"]:
        raise ValueError("Control replay mismatch")
    save(root / "controls.json", dict(kicad=kicad_version(), controls=results))


if __name__ == "__main__":
    main()
