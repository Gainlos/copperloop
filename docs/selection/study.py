"""Rebuild matched decisions and remeasure the selected solver against KiCad."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement import selector
from copperloop.placement.ablation import compact, requests, retained
from copperloop.placement.calibration import load_public
from copperloop.placement.dataset import Plan
from copperloop.placement.study import save
from copperloop.real.sources import DEFAULT_CACHE
from copperloop.trial import kicad_version

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "ablation"


def inputs():
    data = json.loads((ARCHIVE / "summary.json").read_bytes())
    files = {
        f.stem: f
        for d in ("calibration", "recovery", "ablation")
        for f in (HERE.parent / d / "tasks").glob("*.json")
    }
    tasks = {k: json.loads(files[k].read_bytes()) for k in data["cases"]}
    for k, t in tasks.items():
        if t["id"] != k or t["board"] != data["protocol"]["cases"][k]["board"]:
            raise ValueError("Invalid board split")
    bank = selector.build_bank(data, {k: t["observation"] for k, t in tasks.items()})
    if bank != json.loads(Path(selector.__file__).with_suffix(".json").read_bytes()):
        raise ValueError("Training evidence changed")
    return data, tasks, bank


def run(folder, task, case, training):
    folder.mkdir()
    problem = load_public(folder, DEFAULT_CACHE, task)
    view = problem.view
    values = selector.rank(training)
    fixed = max(values, key=values.get)
    rows = []
    for i, state in enumerate(case["states"]):
        dest = folder / f"S{i:02}"
        seed = case["measurements"][state["start"]]
        first = problem.submit(dest / "0", Plan.model_validate(seed["plan"]))
        if compact(view, first) != seed:
            raise ValueError("Start mismatch")
        goals = requests(view, first)
        if state["requests"] != [g.model_dump(mode="json") for g in goals]:
            raise ValueError("Unmatched instructions")
        history = [first]
        steps = []
        exhausted = False
        for goal in goals:
            try:
                plan, trace = selector.choose(training, view, goal, history)
            except ValueError as exc:
                if not str(exc).startswith("No distinct placement"):
                    raise
                exhausted = True
                break
            row = problem.submit(dest / str(len(history)), plan)
            history.append(row)
            steps.append(
                dict(
                    **trace["selection"],
                    chosen=trace["chosen"],
                    anchor=trace["anchor"],
                    **compact(view, row),
                )
            )
            if row["passed"]:
                break
        winner = retained(range(len(history)), history)
        scores = {m: state["arms"][m]["score"] for m in ("full", "single", "original")}
        scores.update(static=state["arms"][fixed]["score"], adaptive=history[winner]["score"])
        rows.append(
            dict(
                case=task["id"],
                board=task["board"],
                source=state["source"],
                index=i,
                initial=first["score"],
                attempts=steps,
                scores=scores,
                selected=winner,
                static=fixed,
                exhausted=exhausted,
            )
        )
    save(folder / "rows.json", rows)
    print(task["id"], len(rows), flush=True)
    return rows


def report(root, data):
    template = (HERE / "report.html").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    (root / "index.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")
    print((root / "index.html").as_uri())


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    group = cmd.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true")
    group.add_argument("--report", type=Path)
    group.add_argument("--replay", type=Path)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    args = cmd.parse_args()
    prior = json.loads((args.report or args.replay).read_bytes()) if not args.run else None
    root = workspace(args.out)
    if args.report:
        report(root, prior)
        return
    archive, tasks, bank = inputs()
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [
            pool.submit(
                run, root / k, t, archive["cases"][k], selector.training_for(t["board"], bank)
            )
            for k, t in tasks.items()
        ]
        rows = [r for job in jobs for r in job.result()]
    data = dict(kicad=kicad_version(), rows=rows)
    save(root / "summary.json", data)
    if args.replay and data["rows"] != prior["rows"]:
        raise ValueError("Replay mismatch")
    report(root, data)


if __name__ == "__main__":
    main()
