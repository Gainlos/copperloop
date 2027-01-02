"""Run the deterministic replacement experiment and export controlled engineering files."""

import json
from pathlib import Path

from ..revision import core
from ..transferlab.contract import need
from . import archive, delivery, orders, review, study


def arguments(cmd):
    sub = cmd.add_parser(
        "comparator", help="Select and qualify an active comparator replacement"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "explore", "report", "screen", "compare", "build", "verify"):
        p = sub.add_parser(name)
        if name == "build":
            p.add_argument("order", choices=orders.ORDERS)
            choice = p.add_mutually_exclusive_group()
            choice.add_argument("--mode", choices=(*orders.MODES, "initial"), default="joint")
            choice.add_argument("--selection", type=Path)
        elif name == "verify":
            p.add_argument("folder", type=Path)
            p.add_argument("--receipt", required=True)
        else:
            p.add_argument("archive", type=Path)
        if name in ("verify", "screen"):
            p.add_argument("--image", required=True)
        if name == "screen":
            p.add_argument("--guest", required=True)
        if name in ("build", "verify", "screen", "report"):
            p.add_argument("--out", type=Path, required=True)
        if name == "compare":
            p.add_argument("runs", nargs=2, type=Path)


def run(args):
    match args.action:
        case "build":
            return delivery.build(args.order, args.mode, args.out, args.selection)
        case "verify":
            return delivery.verify(args.folder, args.receipt, args.image, args.out)
        case "explore":
            return archive.explore(args.archive)
        case "check":
            return archive.verified(args.archive)[0]["totals"]
        case "report":
            from . import dashboard

            return dashboard.save(args.archive, args.out)
        case "screen":
            review.pinned(args.archive)
            data = study.run(args.archive, args.image, args.guest, args.out)
            review.inspect(args.archive, data)
            return dict(decisions=len(data["decisions"]), fresh_native=len(data["grades"]))
        case "compare":
            need(args.runs[0].resolve() != args.runs[1].resolve(), "distinct_runs")
            return archive.compare(
                args.archive, *(core._read_record(p / "measurements.json") for p in args.runs)
            )["totals"]
        case _:
            raise ValueError("action")


def main(args):
    data = run(args)
    print(json.dumps(data, sort_keys=True, allow_nan=False))
    return 0 if data.get("passed", data.get("calibrated", True)) else 2
