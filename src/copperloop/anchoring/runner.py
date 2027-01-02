"""Run the predefined native-reader audit or replay recorded decisions."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..pool.catalog import CACHE
from ..transferlab.contract import need
from . import audit, study


def arguments(cmd):
    sub = cmd.add_parser(
        "anchoring", help="Recheck added ground contacts against existing native observations"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "compare", "screen"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "compare":
            p.add_argument("runs", nargs=2, type=Path)
        if action == "screen":
            p.add_argument("--image", required=True)
            p.add_argument("--cache", type=Path, default=CACHE)
            p.add_argument("--out", type=Path, required=True)


def run(args):
    folder = args.archive
    audit.pinned(folder)
    if args.action == "check":
        return audit.load(folder)["totals"]
    if args.action == "screen":
        data = study.run(folder, args.cache, args.image, args.out)
        return dict(cases=len(data["records"]), readings=len(data["records"]))
    paths = [p / "measurements.json" for p in args.runs]
    need(not paths[0].samefile(paths[1]), "distinct_runs")
    return audit.compare(folder, *(parse(p.read_bytes()) for p in paths))["totals"]


def main(args):
    try:
        result = run(args)
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        ArithmeticError,
    ) as exc:
        raise ValueError("unreadable_study") from exc
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 2 if args.action == "compare" and not result["calibrated"] else 0
