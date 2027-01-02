"""Verify and publish an offline read-only view of stock-dependent choices."""

import json
from pathlib import Path

from . import frontier as f
from . import view

LOCK = "8b7b9ee80952c2bad8c61fb1cca0461ddf6587a792e44a9ce2825667e4eb0978"


def check(folder, repeat=False, out=None):
    doc = f.r.core._read_record(folder / "study.json")
    f.need(f.r.pin(doc) == LOCK, "study")
    stats, rows, _ = f.calculate(folder, repeat)
    f.need(stats == doc, "verification")
    if out is not None:
        with out.open("x", encoding="utf-8") as stream:
            stream.write(view.render(rows))
    return dict(
        repeated=repeat,
        orders=stats["orders"],
        switches=stats["switches"],
        errors=len(stats["errors"]),
        counts=stats["counts"],
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "reserveaudit", help="Verify all inventory preference breakpoints"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "repeat", "report"):
        arg = sub.add_parser(action)
        arg.add_argument("folder", type=Path)
        if action == "report":
            arg.add_argument("out", type=Path)


def main(a):
    result = check(a.folder, a.action == "repeat", getattr(a, "out", None))
    print(json.dumps(result, sort_keys=True))
    return 0
