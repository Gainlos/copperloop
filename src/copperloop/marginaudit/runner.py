"""Verify the fixed-budget cross-product margin comparison."""

import json
from pathlib import Path

from . import study as t

LOCK = "a76a98f52ddc04d7e038338ab963d1285c0d4952387b0e316e2b8f88d53952a7"


def load(folder):
    doc = t.source.core._read_record(folder / "study.json")
    t.need(t.pin(doc) == LOCK and doc["protocol"] == t.policy(folder), "archive")
    return doc


def check(folder, repeat=False):
    doc = load(folder)
    t.need(t.calculate(folder, repeat) == doc, "comparison")
    return dict(replayed=repeat, results=doc["results"])


def inspect(folder, name):
    load(folder)
    case = next((case for case in t.s.population() if case[1] == name), None)
    t.need(case is not None, "case")
    read, truth = t.s.adapters(case)
    origin = read(t.s.ORIGIN)
    width = 7 if case[0] == "lever" else 5
    pts, rows = t.participant.measure(origin, width, read)
    probes = [(t.s.ORIGIN, origin), *zip(pts, rows, strict=True)]
    corners = [(x, read(x)) for x in t.s.CORNERS]
    channels = {}
    for j, label in enumerate(t.s.LABELS[case[0]]):
        local = min((v[j], x) for x, v in probes)
        worst = min((v[j], x) for x, v in corners)
        t.need(worst[0] == truth[j], "oracle")
        channels[label] = dict(observed=local, actual=worst, selected=j < width)
    return dict(case=case, observations=probes, channels=channels)


def arguments(cmd):
    sub = cmd.add_parser(
        "marginaudit", help="Check voltage estimates and choices on two fixtures"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "repeat", "inspect"):
        arg = sub.add_parser(action)
        arg.add_argument("folder", type=Path)
        if action == "inspect":
            arg.add_argument("name")


def main(a):
    result = (
        inspect(a.folder, a.name)
        if a.action == "inspect"
        else check(a.folder, a.action == "repeat")
    )
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return 0
