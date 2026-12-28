"""Remeasure the guarded solver on the exact failures from v0.6.3."""

import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

from copperloop.benchmark.runner import workspace
from copperloop.placement import selector
from copperloop.placement.study import save
from copperloop.trial import kicad_version

HERE = Path(__file__).resolve().parent
SELECTION = HERE.parent / "selection"
sys.path.insert(0, str(SELECTION))
BASELINE = "2deb9e53d55d565cd2696e650d39a626743f20def9eb07bd0da50a0c2121e0a3"


def inputs():
    import study
    from selection_audit import verify

    source = (SELECTION / "summary.json").read_bytes()
    if hashlib.sha256(source).hexdigest() != BASELINE:
        raise ValueError("Unexpected adaptive baseline")
    archive, tasks, bank = study.inputs()
    reference = json.loads(source)["rows"]
    verify(reference, archive, tasks, bank)
    scores = {(r["case"], r["index"]): r["scores"]["adaptive"] for r in reference}
    return archive, tasks, bank, scores


def single_check(training, view, goal, history, *, reason):
    """Exploratory control. Disable one of the two vetoes for every retry."""
    selection = selector.decide(training, view, history, guard=True)
    rejected = reason in selection["confidence"]["reasons"]
    plan, trace = selector.choose(training, view, goal, history, guard=rejected)
    selection["confidence"]["reasons"] = [reason] if rejected else []
    trace["selection"].update(
        proposed=selection["proposed"], fallback=rejected, confidence=selection["confidence"]
    )
    return plan, trace


def measure(root, archive, tasks, bank, scores, reason=None):
    from study import run

    method = (
        partial(single_check, reason=reason) if reason else partial(selector.choose, guard=True)
    )
    cases = archive["cases"]
    if reason:
        cases = {k: dict(c, states=c["states"][:1]) for k, c in cases.items()}
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = [
            pool.submit(
                run,
                root / k,
                t,
                cases[k],
                selector.training_for(t["board"], bank),
                method,
                adaptive_scores=scores,
            )
            for k, t in tasks.items()
        ]
        rows = [r for job in jobs for r in job.result()]
    return dict(kicad=kicad_version(), rows=rows)


def controls(root, evidence):
    groups = {}
    for reason in ("small_gain", "weak_support"):
        folder = root / reason
        folder.mkdir()
        groups[reason] = measure(folder, *evidence, reason=reason)["rows"]
    return dict(kicad=kicad_version(), controls=groups)


def report(root, data, evidence):
    from guard_audit import analyze

    extra = json.loads((HERE / "controls.json").read_bytes())["controls"]
    stats = analyze(data, *evidence, extra)
    save(root / "statistics.json", stats)
    template = (HERE / "report.html").read_text(encoding="utf-8")
    archive, tasks, _, _ = evidence
    prior = json.loads((SELECTION / "summary.json").read_bytes())["rows"]
    poses = []
    for row, previous in zip(data["rows"], prior, strict=True):
        case = archive["cases"][row["case"]]
        state = case["states"][row["index"]]
        initial = case["measurements"][state["start"]]
        adaptive = [initial, *previous["attempts"]][previous["selected"]]
        full = case["measurements"][state["arms"]["full"]["selected"]]
        poses.append(dict(start=initial["plan"], adaptive=adaptive["plan"], full=full["plan"]))
    content = dict(
        **data,
        statistics=stats,
        poses=poses,
        views={k: t["observation"] for k, t in tasks.items()},
        controls={k: {r["case"]: r["scores"]["guarded"] for r in rs} for k, rs in extra.items()},
    )
    payload = json.dumps(content, ensure_ascii=False).replace("<", "\\u003c")
    (root / "index.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")
    print((root / "index.html").as_uri())


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    group = cmd.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true")
    group.add_argument("--report", type=Path)
    group.add_argument("--replay", type=Path)
    cmd.add_argument("--out", type=Path, default=Path("runs"))
    cmd.add_argument("--controls", action="store_true", help="Run the two single-check comparisons")
    args = cmd.parse_args()
    prior = json.loads((args.report or args.replay).read_bytes()) if not args.run else None
    root = workspace(args.out)
    evidence = inputs()
    if args.controls:
        if args.report:
            cmd.error("--controls requires --run or --replay")
        extra = controls(root, evidence)
        save(root / "controls.json", extra)
        if args.replay and extra["controls"] != prior["controls"]:
            raise ValueError("Control replay mismatch")
        return
    if args.report:
        report(root, prior, evidence)
        return
    data = measure(root, *evidence)
    save(root / "summary.json", data)
    if args.replay and data["rows"] != prior["rows"]:
        raise ValueError("Replay mismatch")
    report(root, data, evidence)


if __name__ == "__main__":
    main()
