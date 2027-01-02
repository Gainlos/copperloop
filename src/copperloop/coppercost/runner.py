"""Recalculate length and via edits or compare captured KiCad files."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..netwindow import runner as window
from ..revision import core
from ..transferlab.contract import need
from . import archive, geometry

LOCK = "d19fb9c52b72e8156afff46c463c0973e7da48bcefa6013f456a8f7beb3913c5"


def protocol(folder):
    return dict(
        fixture=archive.samples.LOCK,
        runs=archive.runs.LOCK,
        sources={k.__name__: digest(Path(k.__file__).read_bytes()) for k in (archive, geometry)},
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(pin(meta) == LOCK and meta["protocol"] == protocol(folder), "study")
    rows = window.read(folder / "routes.json.gz", meta["payload"])["rows"]
    return meta, rows


def check(folder):
    meta, rows = load(folder)
    stats = archive.audit(rows, folder.parent)
    need(pin(stats) == pin(meta["results"]), "measurements")
    return stats


def arguments(cmd):
    sub = cmd.add_parser(
        "coppercost", help="Compare preserved and rerouted copper centerlines"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("number", type=int, choices=range(1, 13))
        if name == "compare":
            p.add_argument("fixtures", nargs=2, type=Path)
            p.add_argument("campaigns", nargs=2, type=Path)


def main(a):
    stats = check(a.folder)
    if a.action == "inspect":
        out = stats["changes"][a.number - 1]
    elif a.action == "compare":
        raw = archive.extract(a.folder.parent, a.fixtures, a.campaigns)
        out = dict(matches=pin(raw) == pin(load(a.folder)[1]), reran_native=False)
    else:
        out = dict(
            fixtures=stats["samples"],
            deliveries=stats["decisions"],
            routing_variants=len(stats["changes"]),
            reran_native=False,
        )
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
