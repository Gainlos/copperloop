"""One independent v0.6.2 recovery run for each certified new task."""

import argparse
import asyncio
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.models import DEFAULT_MODEL, live_model
from copperloop.placement.calibration import load_public
from copperloop.placement.controller import execute, submit_goal
from copperloop.placement.dataset import LIMIT, TradeGoal
from copperloop.placement.repair import submit_repair
from copperloop.placement.runner import result
from copperloop.placement.study import save
from copperloop.real.sources import DEFAULT_CACHE
from copperloop.trial import kicad_version

HERE = Path(__file__).resolve().parent


def run(path, root, cache, dsh, prior):
    key = path.stem
    folder = root / key
    folder.mkdir()
    problem = load_public(folder, cache, json.loads(path.read_bytes()))
    if prior is None:
        outcome = asyncio.run(
            execute(folder, problem, "hybrid", live_model(DEFAULT_MODEL, dsh=dsh), recover=True)
        )
    else:
        records = []
        for i, a in enumerate(prior["attempts"]):
            if i >= LIMIT or (records and records[-1]["passed"]):
                raise ValueError("Invalid retry count")
            submit = submit_repair if i else submit_goal
            records.append(
                submit(
                    problem, folder / f"{i + 1:02}", TradeGoal.model_validate(a["goal"]), records
                )
            )
        outcome = records, prior["error"], prior["usage"]
    trial = result(key, "hybrid-recover", *outcome)
    save(folder / "result.json", trial)
    trial["attempts"] = [
        {k: a[k] for k in ("goal", "plan", "checks", "passed", "score")}
        | dict(raw=a["trade"]["raw"], repair=a.get("repair"))
        for a in trial["attempts"]
    ]
    if prior is not None and prior != trial:
        raise ValueError(f"Replay mismatch for {key}")
    print(key, trial["score"], trial["error"] or "", flush=True)
    return trial


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    actions = cmd.add_mutually_exclusive_group()
    actions.add_argument(
        "--live", action="store_true", help="Authorize one paid trial per admitted task"
    )
    actions.add_argument("--replay", type=Path)
    cmd.add_argument("--dsh", action="store_true")
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    args = cmd.parse_args()
    if args.dsh and not args.live:
        cmd.error("--dsh requires --live")
    tasks = {p.stem: p for p in sorted((HERE / "tasks").glob("*.json"))}
    expected = {
        row["id"]
        for row in json.loads((HERE / "admission.json").read_bytes())["cases"]
        if row["status"] == "accepted"
    }
    if not tasks or set(tasks) != expected:
        raise ValueError("Incomplete task set")
    if not (args.live or args.replay):
        print(DEFAULT_MODEL, len(tasks), "trials", list(tasks))
        return
    prior = json.loads(args.replay.read_bytes()) if args.replay else None
    if args.replay and (prior["model"] != DEFAULT_MODEL or set(prior["trials"]) != expected):
        raise ValueError("Unexpected archived runs")
    root = workspace(args.out)
    with ProcessPoolExecutor(max_workers=3, mp_context=get_context("spawn")) as pool:
        jobs = {
            k: pool.submit(
                run, p, root, args.cache, args.dsh, prior["trials"][k] if prior else None
            )
            for k, p in tasks.items()
        }
        trials = {k: job.result() for k, job in jobs.items()}
    save(root / "models.json", dict(model=DEFAULT_MODEL, kicad=kicad_version(), trials=trials))
    print("Matched" if prior else "Completed", len(trials), "trials")
    if args.live and any(t["error"] for t in trials.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
