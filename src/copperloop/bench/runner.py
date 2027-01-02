"""Public design workbench and historical experiment entry points."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..multiplex import planner
from ..transferlab.contract import need
from . import archive, briefs, experiment, live, operator, review


def arguments(cmd):
    sub = cmd.add_parser(
        "monitor", help="Measure, revise and submit a two-input monitor over MCP"
    ).add_subparsers(dest="action", required=True)
    for name in ("serve", "demo", "inspect", "review", "verify", "check", "screen", "compare"):
        p = sub.add_parser(name)
        if name in ("serve", "demo"):
            p.add_argument("case", choices=briefs.CASES)
        if name == "demo":
            p.add_argument("--mode", choices=briefs.MODES, default="complete")
        if name in ("inspect", "review", "verify"):
            p.add_argument("folder", type=Path)
            p.add_argument("--receipt", required=True)
        if name in ("verify", "screen"):
            p.add_argument("--image", required=True)
        if name in ("serve", "demo", "verify", "screen", "review"):
            p.add_argument("--out", type=Path, required=True)
        if name in ("check", "compare", "screen"):
            p.add_argument("archive", type=Path)
        if name == "screen":
            p.add_argument("--guest", required=True)
        if name == "compare":
            p.add_argument("runs", type=Path, nargs=2)


def run(args):
    if args.action == "serve":
        live.Endpoint(live.Host(args.case, args.out)).run(transport="stdio")
        return None
    if args.action == "demo":
        host = live.Host(args.case, args.out)
        result = operator.solve(host.ask, args.mode, planner)
        return dict(**result, receipt=host.pin, fresh_native=0)
    if args.action == "inspect":
        host = live.read(args.folder, args.receipt)
        return dict(**host.receipt, fresh_native=0)
    if args.action == "review":
        from ..revision import core
        from . import handout

        host = live.read(args.folder, args.receipt)
        core._fresh(args.out, (args.folder,))
        html = handout.render(host)
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(html)
        return dict(receipt=host.pin, fresh_native=0, approved=False)
    if args.action == "verify":
        return live.verify(args.folder, args.receipt, args.image, args.out)
    folder = args.archive
    review.pinned(folder)
    if args.action == "check":
        return archive.load(folder)["totals"]
    if args.action == "screen":
        data = experiment.run(folder, args.image, args.guest, args.out)
        return dict(decisions=len(data["decisions"]), native=len(data["grades"]))
    a, b = [p / "measurements.json" for p in args.runs]
    need(not a.samefile(b), "distinct_batches")
    return archive.compare(folder, parse(a.read_bytes()), parse(b.read_bytes()))["totals"]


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
        raise ValueError("invalid_bench_record") from exc
    if result is not None:
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        if args.action == "verify" and not result["complete"]:
            return 2
        if args.action == "compare" and not result["calibrated"]:
            return 2
    return 0
