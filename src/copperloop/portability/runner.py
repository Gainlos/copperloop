"""Compare redacted controls and exercise the fixed synthetic handoff."""

import json
from pathlib import Path

from ..blind.workorder import parse
from ..transferlab.contract import need
from . import archive, compare


def arguments(cmd):
    sub = cmd.add_parser(
        "portability", help="Audit public calibration and test synthetic handoff paths"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "report", "inspect", "diff", "exercise", "compare"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name == "inspect":
            p.add_argument("task")
        if name == "diff":
            p.add_argument("record", type=Path)
        if name in ("exercise", "report"):
            p.add_argument("--out", type=Path, required=True)
        if name == "exercise":
            p.add_argument("--guest", required=True)
        if name == "compare":
            p.add_argument("batches", nargs=2, type=Path)


def incoming(path):
    need(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1, "report_file")
    with path.open("rb") as f:
        raw = f.read(65537)
    need(len(raw) <= 65536, "report_limit")
    try:
        value = parse(raw)
    except RecursionError as exc:
        raise ValueError("report_depth") from exc
    stack = [(value, 0)]
    while stack:
        obj, level = stack.pop()
        need(level <= 8, "report_depth")
        if isinstance(obj, (dict, list)):
            stack.extend((x, level + 1) for x in (obj.values() if type(obj) is dict else obj))
    return value


def run(args):
    if args.action == "exercise":
        return archive.batch(args.archive, args.out, args.guest)
    if args.action == "compare":
        return archive.paired(args.archive, args.batches)
    report = archive.load(args.archive)
    if args.action == "inspect":
        need(args.task in report["ledger"]["tasks"], "unknown_task")
        return dict(
            task=args.task,
            record=report["ledger"]["tasks"][args.task],
            marker=report["transport"][args.task],
            fresh_official=0,
        )
    if args.action == "diff":
        return compare.compare(report["ledger"], incoming(args.record))
    if args.action == "report":
        from . import dashboard

        dashboard.save(report, args.out)
    return report["totals"]


def main(args):
    r = run(args)
    print(json.dumps(r, sort_keys=True, allow_nan=False))
    return 0 if r.get("complete", True) else 2
