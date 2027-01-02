"""Review static branch synthesis or independently remeasure the submitted circuits."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import readback, search

LOCK = "d2ae3a8bd3d5970252dd4675b220a11cd4f63117c38336fde7e9aaa83f3ae4fb"


def synthesize():
    record = search.build()
    selected = {k: search.supply(x) for k, x in record["selections"].items()}
    seen = {pin(item) for item in selected.values()}
    for f in record["finalists"]:
        parts = search.supply(f)
        if pin(parts) not in seen:
            selected["alternative" + str(len(selected) - len(record["selections"]) + 1)] = parts
            seen.add(pin(parts))
    return {"search": record, "circuits": selected}


def score(items):
    return {
        k: dict(
            circuit=pin(parts),
            nominal=readback.evaluate(parts, False),
            endpoints=readback.evaluate(parts),
        )
        for k, parts in items.items()
    }


def manifest(folder):
    code = {
        k: digest(Path(__file__).with_name(k).read_bytes())
        for k in ("stock.py", "search.py", "readback.py")
    }
    fixed = core._index(
        {
            k: (folder / k).read_bytes()
            for k in ("PLAN.md", "palette.json", "designs.json", "measurements.json")
        }
    )
    return dict(code=code, files=fixed)


def load(folder):
    spec = core._read_record(folder / "study.json")
    need(pin(spec) == LOCK and pin(manifest(folder)) == LOCK, "study")
    items = core._read_record(folder / "designs.json")
    measurements = core._read_record(folder / "measurements.json")
    need(set(measurements) == set(items["circuits"]), "count")
    for k, value in measurements.items():
        need(pin(items["circuits"][k]) == value["circuit"], "circuit")
    return items, measurements


def summary(items, observations):
    return dict(
        space=items["search"]["combinations"],
        finalists=len(items["search"]["finalists"]),
        outcomes={
            k: dict(
                typical=row["nominal"]["failures"],
                stress=row["endpoints"]["failures"],
                ma=[point["current"] for point in row["endpoints"]["readings"]],
            )
            for k, row in observations.items()
        },
    )


def verify(folder):
    items, data = load(folder)
    need(pin(items) == pin(synthesize()), "synthesis")
    actual = score(items["circuits"])
    need(pin(actual) == pin(data), "measurement")
    return summary(items, data)


def arguments(cmd):
    sub = cmd.add_parser(
        "lightlab", help="Inspect lamp reference synthesis and endpoint stress"
    ).add_subparsers(dest="action", required=True)
    for action in ("summary", "check", "inspect"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("arm", choices=("fixed", "nominal", "joint", "alternative1"))


def main(a):
    if a.action == "check":
        value = verify(a.folder)
    else:
        items, data = load(a.folder)
        value = summary(items, data)
        if a.action == "inspect":
            value = dict(parts=items["circuits"][a.arm], measurements=data[a.arm])
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
