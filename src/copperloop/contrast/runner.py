"""Run and review deterministic diagnostic-policy interventions."""

import json
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..pool.catalog import CACHE
from ..revision import core
from ..studio.tools import need
from . import analysis, experiment


def arguments(cmd):
    group = cmd.add_parser(
        "contrast", help="Compare one-step parameter repairs on public layouts"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "report", "freeze", "screen", "compare"):
        p = group.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("freeze", "screen"):
            p.add_argument("--cache", type=Path, default=CACHE)
        if action == "screen":
            p.add_argument("--image", required=True)
        if action in ("compare", "screen"):
            p.add_argument(
                "--plan",
                type=Path,
                help="Directory containing gates.json and assignments.json. Defaults to the archived plan.",
            )
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)
        if action in ("freeze", "screen", "report"):
            p.add_argument("--out", type=Path, required=True)


def run(args):
    ar = args.archive
    need(experiment.lock(ar) == analysis.POLICY, "protocol_mismatch")
    if args.action == "freeze":
        record = experiment.freeze(ar, args.cache, args.out)
        return dict(
            starters=len(record["allocation"]["selected"]),
            unique=len(record["submissions"]),
            matches_fixed_plan=digest(canonical(record)) == analysis.PLAN,
        )
    if args.action == "screen":
        data = experiment.run(ar, args.plan or ar, args.cache, args.image, args.out)
        return dict(
            filesets=len(data["cases"]), matches_fixed_plan=data["assignment"] == analysis.PLAN
        )
    if args.action == "compare":
        paths = [p / "measurements.json" for p in args.runs]
        need(not paths[0].samefile(paths[1]), "distinct_runs_required")
        summary = analysis.compare(ar, args.plan or ar, *(parse(p.read_bytes()) for p in paths))
        return summary["totals"] | dict(
            matches_archive=all(
                p.read_bytes() == (ar / "measurements.json").read_bytes() for p in paths
            )
        )
    summary = analysis.load(ar)
    if args.action == "report":
        from .report import render

        core._fresh(args.out, (ar, CACHE))
        gates = parse((ar / "gates.json").read_bytes())
        plan = parse((ar / "assignments.json").read_bytes())
        render(summary, plan["allocation"], gates, args.out)
    return summary["totals"] | dict(
        native=summary["native"]["decisions"], analytical=summary["analytical"]
    )


def main(args):
    try:
        info = run(args)
    except (
        KeyError,
        AttributeError,
        TypeError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        raise ValueError("invalid_contrast") from exc
    print(json.dumps(info, sort_keys=True, allow_nan=False))
    return 2 if args.action == "compare" and not info["identical"] else 0
