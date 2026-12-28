"""Run the frozen v0.6.3 matched ablations. No model access or downloads."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement.ablation import POLICIES, compare
from copperloop.placement.calibration import load_public
from copperloop.placement.dataset import LIMIT, Plan
from copperloop.placement.memory import identity
from copperloop.placement.runner import plain
from copperloop.placement.search import BEAM
from copperloop.placement.study import save
from copperloop.placement.trade import TARGET
from copperloop.real.sources import DEFAULT_CACHE
from copperloop.trial import kicad_version

HERE = Path(__file__).resolve().parent
CAL = HERE.parent / "calibration"
OLD = HERE.parent / "recovery"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def failures(case, runs):
    """Deduplicate only within one source and task, retaining all provenance labels."""
    seeds = []

    def add(source, origin, a):
        if a["plan"] is None or a["score"] >= TARGET:
            return
        plan = identity(Plan.model_validate(a["plan"]))
        row = {k: a[k] for k in ("plan", "score", "checks", "raw")}
        for old in seeds:
            if old["source"] == source and identity(Plan.model_validate(old["plan"])) == plan:
                if any(old[k] != v for k, v in row.items()):
                    raise ValueError("Conflicting observations of one failed layout")
                old["origin"].append(origin)
                return
        seeds.append(dict(**row, source=source, origin=[origin]))

    add("start", "initial", case["initial"])
    if not seeds:
        raise ValueError("Expected a failed public start")
    for i, a in enumerate(case["local"], 1):
        add("local", f"L{i}", a)
    for r in runs:
        if r["attempts"]:
            add("model", f"{r['mode']}/R{r.get('repeat', 1)}", r["attempts"][0])
    return seeds


def inputs():
    prior = read(OLD / "summary.json")["trials"]
    new = read(HERE / "models.json")["trials"]
    files = {
        p.stem: p
        for folder in (CAL, OLD, HERE)
        for p in (folder / "tasks").glob("*.json")
        if not p.stem.startswith("X")
    }
    if set(prior) & set(new) or set(files) != set(prior) | set(new):
        raise ValueError("Missing or extra public tasks")
    cases = {}
    for path in (CAL / "summary.json", OLD / "extension.json", HERE / "admission.json"):
        for row in read(path)["cases"]:
            key = row["id"]
            if key.startswith("X") or row["status"] != "accepted":
                continue
            if key in cases and cases[key] != row:
                raise ValueError("Conflicting admission records")
            cases[key] = row
    if set(files) != set(cases):
        raise ValueError("Incomplete admission evidence")
    plan = dict(
        dataset="placement-ablation-0.6.3",
        limit=LIMIT,
        beam=BEAM,
        target=TARGET,
        arms=list(POLICIES),
        cases={},
    )
    jobs = {}
    for key, path in sorted(files.items()):
        row = cases[key]
        split = "new" if row["board"] in ("flight", "thermo") else "old"
        task = read(path)
        if (
            task["id"] != key
            or task["board"] != row["board"]
            or task["start"] != row["initial"]["plan"]
        ):
            raise ValueError("Public task differs from its calibration")
        runs = prior[key] if split == "old" else [new[key]]
        seeds = failures(row, runs)
        plan["cases"][key] = dict(
            board=row["board"],
            split=split,
            sha256=digest(path),
            states=[
                dict(
                    source=s["source"],
                    origin=s["origin"],
                    sha256=hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest(),
                )
                for s in seeds
            ],
        )
        jobs[key] = (task, seeds)
    return plan, jobs


def run(folder, cache, task, seeds):
    folder.mkdir()
    problem = load_public(folder, cache, task)

    def submit(i, plan):
        dest = folder / f"M{i:03}"
        row = problem.submit(dest, plan)
        save(dest / "measurement.json", row)
        return row

    case = plain(compare(problem.view, seeds, submit))
    save(folder / "case.json", case)
    print(task["id"], len(seeds), "states", len(case["measurements"]), "measurements", flush=True)
    return case


def collect(root, cache, plan, jobs, workers):
    save(root / "protocol.json", plan)
    with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
        pending = {k: pool.submit(run, root / k, cache, *job) for k, job in jobs.items()}
        cases = {k: p.result() for k, p in pending.items()}
    data = dict(protocol=plan, kicad=kicad_version(), cases=cases)
    save(root / "summary.json", data)
    return data


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    actions = cmd.add_mutually_exclusive_group()
    actions.add_argument("--run", action="store_true")
    actions.add_argument("--replay", type=Path)
    actions.add_argument("--report", type=Path)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    cmd.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = cmd.parse_args()
    plan, jobs = inputs()
    n = sum(len(s) for _, s in jobs.values())
    print(len(jobs), "tasks,", n, "states,", n * len(POLICIES), "policy trials", flush=True)
    if not (args.run or args.replay or args.report):
        print(json.dumps(plan, indent=2))
        return
    archive = args.report or args.replay
    prior = read(archive) if archive else None
    if archive and prior["protocol"] != plan:
        raise ValueError("Unexpected experiment protocol")
    root = workspace(args.out)
    data = prior if args.report else collect(root, args.cache, plan, jobs, args.workers)
    if args.replay:
        if prior["cases"] != data["cases"]:
            raise ValueError("Physical replay differs from published data")
        print(f"Matched all {n} states")
    from audit import report

    report(root, data, plan, jobs)


if __name__ == "__main__":
    main()
