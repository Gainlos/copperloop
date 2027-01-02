"""Replay a public experiment or use a new development submission."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..engineering import review
from ..pool import catalog
from ..revision import core
from ..suite.pack import require
from . import audit, package, report, sandbox, solver, trial


def arguments(cmd):
    group = cmd.add_parser(
        "extend", help="Add and verify a PWM monitor on a development board"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "report", "solve", "export", "verify", "screen", "compare"):
        p = group.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("solve", "export", "verify", "screen"):
            p.add_argument("--cache", type=Path, default=catalog.CACHE)
        if action == "solve":
            p.add_argument("--budget", default=trial.BUDGET, type=int)
        if action == "export":
            p.add_argument("design", type=Path)
        if action in ("verify", "screen"):
            p.add_argument(
                "--image", required=True, help="Local KiCad 10.0.8 and ngspice 44.2 image"
            )
        if action == "verify":
            p.add_argument("submission", type=Path)
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)
        if action not in ("check", "compare"):
            p.add_argument("--out", type=Path, required=True)


def run(args):
    folder = args.archive
    protocol = audit.pinned(folder)
    if args.action == "check":
        summary, _ = audit.load(folder)
        return dict(
            summary["totals"], calibrated=summary["calibrated"], identical=summary["identical"]
        )
    if args.action == "report":
        core._fresh(args.out, (folder, catalog.CACHE))
        rows = audit.rows(folder)
        report.render(rows, args.out)
        return dict(cases=len(rows), recorded=True)
    if args.action == "compare":
        files = [r / "measurements.json" for r in args.runs]
        require(not files[0].samefile(files[1]), "distinct_replays")
        results = audit.compare(folder, *(parse(f.read_bytes()) for f in files))
        return results | dict(
            matches_archive=all(
                f.read_bytes() == (folder / "measurements.json").read_bytes() for f in files
            )
        )
    if args.action == "screen":
        data = trial.run(folder, args.cache, args.image, args.out)
        return dict(cases=len(data["cases"]), policy=protocol)
    base = trial.original(folder, args.cache)
    core._fresh(args.out, (args.cache, folder))
    if args.action == "solve":
        require(0 <= args.budget <= trial.BUDGET, "budget_range")
        solution = solver.solve(base.snapshot[base.paths["pcb"]], args.budget)
        args.out.mkdir(parents=True)
        core._write_record(args.out / "search.json", solution["stats"])
        if solution["design"]:
            core._write_record(args.out / "design.json", solution["design"])
        return solution["stats"]
    if args.action == "export":
        path = args.design
        require(path.is_file() and not path.is_symlink(), "design_file")
        with path.open("rb") as stream:
            return package.publish(base, stream.read(64_001), args.out)
    core._fresh(args.out, (args.submission,))
    raw = review.files(args.submission)
    image = sandbox.resolve(args.image)
    grade = trial.evaluate(image, base, raw)
    require(
        review.files(args.submission) == raw
        and protocol == audit.pinned(folder)
        and base.source() == trial.original(folder, args.cache).source(),
        "input_drift",
    )
    args.out.mkdir(parents=True)
    core._write_record(args.out / "grade.json", dict(grade, policy=protocol, image=image))
    return dict(
        status=grade["status"],
        issue=grade.get("issue"),
        failed=grade.get("electrical", {}).get("failed", []),
        types=grade.get("physical", {}).get("after", {}).get("types", {}),
        production_approved=False,
    )


def main(args):
    try:
        info = run(args)
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("malformed_extension_record") from exc
    print(json.dumps(info, sort_keys=True, allow_nan=False))
    if args.action == "verify":
        return {"pass": 0, "unresolved": 2}.get(info["status"], 1)
    if args.action == "compare":
        return 0 if info["calibrated"] else 2
    if args.action == "solve" and info["status"] != "proposed":
        return 1
    return 0
