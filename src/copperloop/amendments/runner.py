"""Check and inspect paired changing-authority experiments."""

import json
from pathlib import Path

from ..revision import core
from ..transferlab.contract import need
from . import archive, events, study


def arguments(cmd):
    sub = cmd.add_parser(
        "amendments", help="Replay order changes and compare receipt refresh strategies"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "screen", "compare", "report"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            p.add_argument("case", choices=sorted(events.roster()))
            p.add_argument("--arm", choices=events.ARMS, default="selective")
        if action in ("screen", "report"):
            p.add_argument("--out", type=Path, required=True)
        if action == "screen":
            p.add_argument("--image", required=True)
            p.add_argument("--guest", required=True)
        if action == "compare":
            p.add_argument("batches", nargs=2, type=Path)


def run(args):
    p = args.archive
    if args.action == "screen":
        archive.pinned(p)
        data = study.run(p, args.image, args.guest, args.out)
        return dict(decisions=len(data["decisions"]), paired=False)
    if args.action == "compare":
        need(args.batches[0].resolve() != args.batches[1].resolve(), "distinct_runs")
        return archive.compare(
            p, *(core._read_record(k / "measurements.json") for k in args.batches)
        )["totals"]
    data = archive.load(p)
    if args.action == "inspect":
        return dict(
            event=events.roster()[args.case], arm=args.arm, result=data["rows"][args.arm][args.case]
        )
    if args.action == "report":
        from .dashboard import render

        page = render(data)
        core._fresh(args.out, (p.parent,))
        need(".." not in args.out.parts, "output")
        with args.out.open("x", encoding="utf-8") as dest:
            dest.write(page)
    return data["totals"]


def main(args):
    result = run(args)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result.get("complete", True) else 2
