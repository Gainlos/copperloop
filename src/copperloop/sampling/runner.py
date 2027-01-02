"""Command line for the switched-load development series."""

import json
from pathlib import Path

from ..revision import core
from ..transferlab.contract import need
from . import archive, contract, delivery, review, study


def arguments(cmd):
    sub = cmd.add_parser(
        "sampling", help="Revise and verify paired ADC hardware and RV32I timing"
    ).add_subparsers(dest="action", required=True)
    for name in ("build", "verify", "check", "report", "explore", "screen", "compare"):
        p = sub.add_parser(name)
        if name in ("build", "verify"):
            p.add_argument("order", choices=contract.ORDERS)
        else:
            p.add_argument("archive", type=Path)
        if name == "build":
            choice = p.add_mutually_exclusive_group()
            choice.add_argument("--mode", choices=study.MODES, default="joint")
            choice.add_argument("--custom", type=Path)
        if name == "verify":
            p.add_argument("folder", type=Path)
        if name in ("verify", "screen"):
            p.add_argument("--image", required=True)
        if name == "screen":
            p.add_argument("--guest", required=True)
        if name in ("build", "verify", "report", "screen"):
            p.add_argument("--out", type=Path, required=True)
        if name == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def run(args):
    match args.action:
        case "build":
            return delivery.build(args.order, args.mode, args.out, args.custom)
        case "verify":
            return delivery.check(args.order, args.folder, args.image, args.out)
        case "check" | "report":
            if args.action == "report":
                from . import dashboard

                return dashboard.save(args.archive, args.out)
            return archive.load(args.archive)["totals"]
        case "explore":
            return archive.explore(args.archive)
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
    out = run(args)
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0 if out.get("passed", out.get("calibrated", True)) else 2
