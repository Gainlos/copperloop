"""Check dual-version fixture receipts, or independently inspect a local saved version."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import native, traces
from ..leverlab import fixture as f
from ..leverlab import runner as lab
from ..revision import core
from ..transferlab.contract import need
from . import build, controls, parts, readback, sheet, template

LOCK = "5506d4225e8a029518c2b0c51e95cba7153b25ef1dbf98bf088354b13f135e95"


def program():
    modules = (build, controls, parts, readback, sheet, template, native, traces)
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in modules}


def load(folder):
    doc = core._read_record(folder / "study.json")
    need(
        pin(doc) == LOCK
        and doc["plan"] == digest((folder / "PLAN.md").read_bytes())
        and doc["program"] == program(),
        "fixture",
    )
    need(doc["lab"] == lab.LOCK and doc["captures"] == [pin(doc["measured"])] * 2, "replication")
    measurements = lab.load(folder.parent / "v88")
    rows = doc["measured"]["deliveries"]
    need(set(rows) == {pin(x) for x in f.PROBES}, "versions")
    for design, ref in zip(f.PROBES, measurements["controls"], strict=True):
        row = rows[pin(design)]
        readback.native(row["reports"])
        check = row["checked"]
        sel = check["selection"]
        need(
            check["pinout"] == readback.INDEX
            and pin(sel) == pin(lab.inspect(design))
            and sel["failures"] == ref["failures"]
            and list(design) == ref["values"],
            "electrical",
        )
    return doc


def summary(doc):
    rows = doc["measured"]["deliveries"]
    entries = [x["checked"] for x in rows.values()]
    paths = doc["measured"]["routing"]["paths"]
    kinds = {pin([v["segments"], v["vias"], v["mm"]]) for v in entries}
    need(len(kinds) == 1 and len(paths) == 26, "routes")
    return dict(
        versions=len(rows),
        functional=sum(not r["selection"]["failures"] for r in entries),
        pins=34,
        components=13,
        paths=len(paths),
        segments=entries[0]["segments"],
        vias=entries[0]["vias"],
        length_mm=entries[0]["mm"],
        versions_checked=["9.0.8", "10.0.8"],
        warnings={r["version"]: r["drc"]["warning"] for r in next(iter(rows.values()))["reports"]},
    )


def saved(doc, folder, index):
    group = f.PROBES[index]
    expected = doc["measured"]["deliveries"][pin(group)]["checked"]
    files = core._read_snapshot(folder, expected["files"])
    result = readback.inspect(files, doc["stock"], files)
    need(pin(result) == pin(expected), "saved")
    return files


def arguments(cmd):
    sub = cmd.add_parser(
        "leverboard", help="Check an isolated, low voltage comparator fixture"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "compare", "verify"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("inspect", "verify"):
            p.add_argument("index", type=int, choices=range(1, 6))
        if action in ("compare", "verify"):
            p.add_argument("folder", type=Path)


def main(a):
    doc = load(a.archive)
    value = summary(doc)
    if a.action == "inspect":
        value = doc["measured"]["deliveries"][pin(f.PROBES[a.index - 1])]
    if a.action == "compare":
        need(pin(readback.capture(a.folder, doc["stock"])) == doc["captures"][0], "different")
    if a.action == "verify":
        saved(doc, a.folder, a.index - 1)
        value = dict(matched=True, reran_native=False, selection=lab.inspect(f.PROBES[a.index - 1]))
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
