"""Two restricted follow-up audits. No command accepts a user-provided native project."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..pool.catalog import CACHE
from ..transferlab.contract import need
from . import audit, recheck, retake, study


def arguments(cmd):
    sub = cmd.add_parser(
        "concordance", help="Check native diagnostic pairs or replay the grounded schematic reader"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "screen", "compare"):
        p = sub.add_parser(action)
        p.add_argument("study", choices=("pairs", "ground"))
        p.add_argument("archive", type=Path)
        if action == "screen":
            p.add_argument("--cache", type=Path, default=CACHE)
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--image", required=True)
        if action == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def run(args):
    folder = args.archive
    verifier, experiment = (audit, study) if args.study == "pairs" else (recheck, retake)
    verifier.pinned(folder)
    if args.action == "check":
        return verifier.load(folder)["totals"]
    if args.action == "screen":
        data = experiment.run(folder, args.cache, args.image, args.out)
        return dict(
            study=args.study, cases=len(data["rows"] if args.study == "pairs" else data["key"])
        )
    paths = [p / "measurements.json" for p in args.runs]
    need(not paths[0].samefile(paths[1]), "repeat_archive")
    return verifier.compare(folder, *(parse(p.read_bytes()) for p in paths))["totals"]


def main(args):
    try:
        result = run(args)
    except (
        IndexError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        raise ValueError("malformed_concordance") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 2 if args.action == "compare" and result["pending"] else 0
