"""Audit the bounded interaction or inspect an individual controller recording."""

import gzip
import json
from pathlib import Path

from ..biaslab import runner as analog
from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..hubeco import runner as delivery
from ..revision import core
from ..transferlab.contract import need
from . import model, observe, signals

LOCK = "2425fc2d3696f0cbed06e79f79a14fad1553d2f52702076d0f1a566c9f5ed60f"


def load(folder):
    study = core._read_record(folder / "study.json")
    need(
        pin(study) == LOCK and study["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "interlock",
    )
    need(study["analog"] == analog.LOCK and study["delivery"] == delivery.LOCK, "predecessors")
    for name, expected in study["code"].items():
        need(digest(Path(__file__).with_name(name).read_bytes()) == expected, "runtime")
    project = delivery.load(folder.parent / "v81")["measured"]
    curves = signals.curves(folder)
    need(pin(curves) == study["curves"], "signal drift")
    payload = folder / "frames.json.gz"
    need(payload.stat().st_size < 1000000 and not payload.is_symlink(), "framing")
    raw = payload.read_bytes()
    need(digest(raw) == study["payload"], "corrupted")
    decoded = gzip.decompress(raw)
    need([digest(decoded)] * 2 == study["records"], "replication")
    records = parse(decoded)
    need(
        records["code"] == project["controller"]["text"]
        and all(records["guest"][f] == project["summary"]["files"][f] for f in ("hub.c", "hub.h")),
        "controller",
    )
    return study, records, curves


def inspect(records, curves, name, start, limit):
    row = records["rows"][name]
    events = observe.check(name, row, curves)
    count = events["frames"]
    need(0 <= start < count and 1 <= limit <= count, "frame range")
    raw = observe.unpack(row, count)
    return dict(
        events=events,
        frames=[observe.fields(raw, i) for i in range(start, min(count, start + limit))],
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "interlock", help="Replay compiled controller interactions with a measured branch"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "compare", "report"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "inspect":
            p.add_argument("session", choices=list(model.roster()))
            p.add_argument("--start", type=int, default=0)
            p.add_argument("--limit", type=int, default=20)
        if action == "compare":
            p.add_argument("observed", type=Path)
        if action == "report":
            p.add_argument("--out", required=True, type=Path)


def main(args):
    study, records, curves = load(args.archive)
    if args.action == "inspect":
        data = inspect(records, curves, args.session, args.start, args.limit)
    elif args.action == "compare":
        need(pin(core._read_record(args.observed)) == study["records"][0], "different runs")
        data = dict(reproduced=True)
    else:
        data = observe.summary(records, curves)
        need(pin(data) == pin(study["summary"]), "summary")
        if args.action == "report":
            from .view import present

            need(".." not in args.out.parts, "path")
            core._fresh(args.out, (args.archive.parent,))
            html = present(records, curves)
            with args.out.open("x", encoding="utf8") as fh:
                fh.write(html)
    print(json.dumps(data, sort_keys=True, allow_nan=False))
    return 0
