"""Validate the difference between two delivered voltage choices."""

import json
from pathlib import Path

from ..revision import core
from . import evidence as e

LOCK = "069d76d89d23850df5195799c8ef56f7aab4928af056936f1283bc67f244eec2"


def load(folder):
    doc = core._read_record(folder / "study.json")
    e.need(e.pin(doc) == LOCK and doc["protocol"] == e.policy(folder), "archive")
    e.need(e.verify(folder, doc["receipts"]) == doc["verified"], "verification")
    return doc


def arguments(cmd):
    sub = cmd.add_parser(
        "marginboard", help="Read back the two selected voltage designs"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "compare"):
        arg = sub.add_parser(action)
        arg.add_argument("folder", type=Path)
        if action == "compare":
            arg.add_argument("source", type=Path)
            arg.add_argument("output", type=Path)


def main(a):
    doc = load(a.folder)
    if a.action == "check":
        data = doc["verified"]
    else:
        receipts = e.capture(a.folder, a.source, a.output)
        data = dict(
            matches=e.verify(a.folder, receipts) == doc["verified"]
            and e.pin(receipts) == e.pin(doc["receipts"]),
            adopted=False,
        )
    print(json.dumps(data, sort_keys=True, allow_nan=False))
    return 0
