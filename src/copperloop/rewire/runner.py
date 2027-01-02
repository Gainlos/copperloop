"""Check a frozen dispatch book or build a new copy from an authorised project."""

import json
from pathlib import Path

from ..docking import contract
from . import archive, order


def arguments(cmd):
    sub = cmd.add_parser(
        "rewire", help="Single sense-wire ECO witnesses and infeasibility"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "replay"):
        p = sub.add_parser(name)
        p.add_argument("archive", type=Path)
        if name == "inspect":
            p.add_argument("order", choices=list(order.ORDERS))
        if name == "replay":
            p.add_argument("project", type=Path)
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--export", action="store_true")


def run(a):
    data = archive.load(a.archive)
    if a.action == "inspect":
        return next(t for t in data["data"]["entries"] if t["key"] == a.order)
    if a.action == "replay":
        raw = archive.collect(a.archive, a.project, a.out, export=a.export)
        results = archive.report(raw)
        return dict(
            identical=contract.pin(raw) == contract.pin(data["data"]),
            same_assessment=contract.pin(results) == contract.pin(data["summary"]),
            adopted=False,
            summary=results,
        )
    return data["summary"]


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
