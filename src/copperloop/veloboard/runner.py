"""Audit the frozen VP-AUX handoff and check fresh local copies."""

import json
import math
from pathlib import Path

import sexpdata as sx

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import layout, native, traces
from ..leverboard import build
from ..revision import core
from ..transferlab.contract import need
from . import controls, fill, parts, readback, routes, shadow, sheet, template

LOCK = "d86ebeaecba765e861395aa67d0ae76b02ff789cb8c128b8a9c451295f81eeb8"
ARMS = ("baseline", "guard")
FAB = sorted(
    [f"{side}_{layer}.gbr" for side in "BF" for layer in ("Cu", "Mask", "Paste", "Silkscreen")]
    + ["Edge_Cuts.gbr"]
)


def code():
    modules = (
        controls,
        fill,
        parts,
        readback,
        routes,
        shadow,
        sheet,
        template,
        build,
        layout,
        native,
        traces,
    )
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in modules}


def native_gate(reports, items, opened=False):
    connections = sorted(
        [n, r, str(i)] for r, item in items.items() for i, n in enumerate(item["nets"], 1)
    )
    need([r["version"] for r in reports] == ["9.0.8", "10.0.8"], "versions")
    for r in reports:
        need(
            r["refilled"] is True
            and not r["errors"]
            and not r["drc"]["error"]
            and not r["erc"]["error"]
            and r["parity"] == 0
            and r["gerbers"] == FAB
            and r["excellon"] == 1
            and r["components"] == len(items) == 60
            and r["connections"] == len(connections) == 140
            and r["pinout"] == digest(json.dumps(connections).encode()),
            "native exports",
        )
        if opened:
            need(r["opens"] > 0, "undetected cut")
        else:
            need(r["opens"] == 0, "open circuit")


def measure(files, items):
    info = readback.inspect(files, items)
    board = files[controls.BOARD]
    doc = sx.loads(board.decode())
    length = math.fsum(
        math.dist(layout.get(s, "start")[1:3], layout.get(s, "end")[1:3])
        for s in layout.children(doc, "segment")
    )
    return dict(**info, mm=round(length, 6), projection=shadow.inspect(board))


def capture(root, base):
    need(
        root.is_dir()
        and not root.is_symlink()
        and {f.name for f in root.iterdir()}
        == {"catalog.json", "routes.json", "native.json", "opened.json", "project"},
        "batch",
    )
    catalog = core._read_record(root / "catalog.json")
    items = parts.assemble(base, catalog["jack"])
    need(
        set(catalog["rows"])
        == {item["mpn"] for ref, item in items.items() if not ref.startswith("TP")},
        "order codes",
    )
    routing = core._read_record(root / "routes.json")
    need(
        len(routing["routes"]) == 81
        and len(routing["stitches"]) == 29
        and all(x[1] for x in routing["stitches"]),
        "routes",
    )
    live = core._read_record(root / "native.json")
    saved = core._read_snapshot(root / "project", live["files"])
    cut = core._read_record(root / "opened.json")
    need(cut["files"] == core._index(controls.opened(saved)), "negative identity")
    native_gate(live["reports"], items)
    native_gate(cut["reports"], items, True)
    return dict(
        catalog=catalog, routing=routing, live=live, cut=cut, geometry=measure(saved, items)
    )


def gate(arms, items):
    original, selected = [arms[k] for k in ARMS]
    need(original["routing"]["placement"] == selected["routing"]["placement"], "sites")
    need(original["catalog"] == selected["catalog"], "parts")
    diff = [k for k, v in original["live"]["files"].items() if selected["live"]["files"][k] != v]
    need(diff == [controls.BOARD], "routing only")
    for r in (original, selected):
        native_gate(r["live"]["reports"], items)
        native_gate(r["cut"]["reports"], items, True)
    for k in shadow.WATCH:
        before = original["geometry"]["projection"][k]
        after = selected["geometry"]["projection"][k]
        need(
            before["length_mm"] == after["length_mm"]
            and before["gap_mm"] > 0
            and after["gap_mm"] == after["vias"] == after["back_mm"] == 0
            and not after["crossings"]
            and not after["overlap_mm2"],
            "projection",
        )


def load(folder):
    doc = core._read_record(folder / "study.json")
    need(
        pin(doc) == LOCK
        and doc["plan"] == digest((folder / "PLAN.md").read_bytes())
        and doc["program"] == code()
        and doc["parents"] == parts.PARENTS,
        "seal",
    )
    for arm, r in doc["arms"].items():
        need(doc["receipts"][arm] == [pin(r)] * 2, "repeat")
    items = parts.assemble(folder.parent, doc["arms"]["guard"]["catalog"]["jack"])
    need(pin(items) == doc["assembly"], "assembly")
    gate(doc["arms"], items)
    return doc, items


def verify(folder, project, arm="guard", negatives=False):
    doc, items = load(folder)
    row = doc["arms"][arm]
    files = core._read_snapshot(project, row["live"]["files"])
    need(measure(files, items) == row["geometry"], "geometry")
    if negatives:
        need(controls.run(files, items) == doc["negative"][arm], "negative")
    return files


def summary(doc):
    out = {}
    for key, row in doc["arms"].items():
        metrics = row["geometry"]
        out[key] = dict(
            files=pin(row["live"]["files"]),
            mm=metrics["mm"],
            segments=metrics["segments"],
            vias=metrics["vias"],
            missing_mm=round(sum(e["gap_mm"] for e in metrics["projection"].values()), 6),
            warnings={r["version"]: r["drc"]["warning"] for r in row["live"]["reports"]},
            cuts=[r["opens"] for r in row["cut"]["reports"]],
        )
    return dict(
        components=60,
        ordered=54,
        probes=6,
        connections=140,
        nets=26,
        routes=out,
        controls=len(doc["negative"]["guard"]),
        selected="guard",
        native_rerun=False,
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "veloboard", help="Audit two versions of the VP-AUX simulation project"
    ).add_subparsers(dest="action", required=True)
    for task in ("check", "inspect", "verify", "compare", "controls"):
        c = sub.add_parser(task)
        c.add_argument("folder", type=Path)
        if task != "check":
            c.add_argument("--arm", choices=ARMS, default="guard")
        if task in ("verify", "compare", "controls"):
            c.add_argument("project", type=Path)


def main(a):
    doc, items = load(a.folder)
    result = summary(doc)
    if a.action == "compare":
        need(
            pin(capture(a.project, a.folder.parent)) == doc["receipts"][a.arm][0], "different batch"
        )
    if a.action == "inspect":
        result = dict(geometry=doc["arms"][a.arm]["geometry"], items=items)
    if a.action in ("verify", "controls"):
        verify(a.folder, a.project, a.arm, a.action == "controls")
        result = dict(
            arm=a.arm,
            matched=True,
            native_rerun=False,
            negative=doc["negative"][a.arm] if a.action == "controls" else {},
        )
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
