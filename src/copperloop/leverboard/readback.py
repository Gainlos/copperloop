"""Read the frozen fixture independently, including comparator polarity and BOM."""

import csv
import io
import json
from math import dist

import sexpdata as sx

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import layout as l
from ..leverlab import fixture as f
from ..leverlab import runner as analysis
from ..revision import core
from ..transferlab.contract import need
from . import build, parts

PINS = {
    "V12": "J5.1 R1.1 C1.1 U1.8",
    "V5": "J5.2 C2.1 R4.1 R6.1 R8.1",
    "LOW": "R4.2 R5.1 U1.2",
    "HIGH": "R6.2 R7.1 U1.5",
    "LEVER": "J3.1 R1.2 R2.1",
    "SENSE": "R2.2 R3.1 U1.3 U1.6",
    "BRAKE": "J5.3 R8.2 U1.1 U1.7",
    "GND": "J3.2 J5.4 U1.4 R3.2 R5.2 R7.2 C1.2 C2.2",
}
VARIABLE = ("R1", "R4", "R6")
EXPECTED = sorted([[net, *pad.split(".")] for net, pads in PINS.items() for pad in pads.split()])
INDEX = digest(json.dumps(EXPECTED).encode())


def bill(content, stock):
    data = csv.DictReader(io.StringIO(content.decode()), strict=True)
    need(data.fieldnames == parts.COLUMNS, "BOM headers")
    items = list(data)
    refs = {item["reference"]: item for item in items}
    need(len(items) == len(refs) == 13 and set(refs) == set(parts.NETS), "BOM items")
    ohms = {v: k for k, v in f.PARTS.items()}
    need(all(refs[k]["mpn"] in ohms for k in VARIABLE), "inventory")
    design = tuple(ohms[refs[k]["mpn"]] for k in VARIABLE)
    components = parts.build(stock, design)
    need(parts.bom(components) == content, "bill")
    return design, components


def inspect(files, stock, base):
    need(
        files.keys() == base.keys() and files["board.kicad_pro"] == build.pro(), "file set or rules"
    )
    design, items = bill(files["bom.csv"], stock)
    board = sx.loads(files["board.kicad_pcb"].decode())
    sch = sx.loads(files["board.kicad_sch"].decode())
    footprints = l.refs(board, "footprint")
    symbols = l.refs(sch, "symbol")
    need(
        footprints.keys() == symbols.keys() == items.keys()
        and len(l.children(board, "footprint")) == len(l.children(sch, "symbol")) == 13,
        "references",
    )
    names = {row[1]: row[2] for row in l.children(board, "net")}
    conn = []
    for k, item in items.items():
        fp, sym = footprints[k], symbols[k]
        need(l.get(fp, "path")[1] == "/" + str(l.get(sym, "uuid")[1]), "link")
        need(fp[1] == item["footprint"] == l.prop(sym, "Footprint"), "package")
        for field, code in (("MPN", "mpn"), ("Value", "value"), ("Manufacturer", "manufacturer")):
            need(l.prop(fp, field) == item[code] == l.prop(sym, field), "field")
        for pad in l.children(fp, "pad"):
            node = l.get(pad, "net")
            need(
                names[node[1]] == node[2]
                and l.get(pad, "pinfunction")[1] == item["pins"][int(pad[1]) - 1],
                "pad",
            )
            conn.append([node[2], k, pad[1]])
    need(sorted(conn) == EXPECTED, "wiring")
    need(
        l.get(l.get(board, "general"), "thickness")[1] == 1.6
        and [x[1] for x in l.get(board, "layers")[1:] if x[1].endswith(".Cu")] == ["F.Cu", "B.Cu"],
        "stackup",
    )
    edges = l.get(board, "gr_rect")
    need(l.get(edges, "start")[1:] == [80, 60] and l.get(edges, "end")[1:] == [125, 94], "outline")
    rebuilt = build.project(base["board.kicad_pcb"], stock, design)
    need(core._index(rebuilt) == core._index(files), "protected content")
    length = sum(
        dist(l.get(s, "start")[1:], l.get(s, "end")[1:]) for s in l.children(board, "segment")
    )
    return dict(
        files=core._index(files),
        selection=analysis.inspect(design),
        pinout=INDEX,
        segments=len(l.children(board, "segment")),
        vias=len(l.children(board, "via")),
        mm=round(length, 3),
    )


def native(reports):
    need([r["version"] for r in reports] == ["9.0.8", "10.0.8"], "versions")
    for r in reports:
        need(
            r["refilled"] is True
            and not r["errors"]
            and not r["drc"]["error"]
            and not r["erc"]["error"]
            and r["opens"] == r["parity"] == 0
            and r["components"] == 13
            and r["connections"] == 34
            and r["pinout"] == INDEX
            and len(set(r["gerbers"])) == 9
            and r["excellon"] == 1,
            "native",
        )


def capture(root, stock, designs=f.PROBES):
    expected = {pin(d) for d in designs}
    need(
        root.is_dir()
        and not root.is_symlink()
        and {p.name for p in root.iterdir()} == expected | {"routing.json"},
        "population",
    )
    info = core._read_record(root / "routing.json")
    data = {}
    base = None
    for design in designs:
        path = root / pin(design)
        need(
            path.is_dir()
            and not path.is_symlink()
            and {p.name for p in path.iterdir()} == {"native.json", "project"},
            "folder",
        )
        receipt = core._read_record(path / "native.json")
        files = core._read_snapshot(path / "project", receipt["files"])
        need(pin(receipt["design"]) == pin(design), "design")
        native(receipt["reports"])
        base = base or files
        row = inspect(files, stock, base)
        need(row["selection"]["design"] == tuple(design), "readback")
        data[pin(design)] = dict(checked=row, reports=receipt["reports"])
    return dict(routing=info, deliveries=data)
