"""Independent structural checks on a saved public development upgrade."""

import copy
import csv
import io
import json
import math
from pathlib import Path

import sexpdata as sx

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hub import exercise
from ..transferlab.contract import need
from . import layout, native, produce, window
from .layout import children, get, named, prop, refs

# Explicit endpoint contract, deliberately separate from the placement & routing code.
NETS = {
    "A2_EN": "U5.43 U11.3 R28.1",
    "A2_OK": "U5.26 U11.4 R29.2",
    "A2_LIMIT": "U11.5 R27.1",
    "A2_OUT": "U11.6 J7.1 C20.1 R30.2 R31.1 R32.1",
    "A2_SENSE": "R32.2 R33.1 U12.3 U13.4",
    "A2_ABOVE": "U5.44 U12.1",
    "A2_BELOW": "U5.45 U13.1",
    "A2_LOW": "R34.2 R35.1 U12.4",
    "A2_HIGH": "R36.2 R37.1 U13.3",
    "REF_LOW": "R34.1 U12.5",
    "REF_HIGH": "R36.1 U13.5",
    "SYS5": "U11.1 C19.1 R30.1",
    "VDD3V3": "R29.1 U12.6 U13.6 C21.1 C22.1",
    "GND": "U11.2 J7.2 R27.2 R28.2 C19.2 C20.2 R31.2 R33.2 U12.2 U13.2 R35.2 R37.2 C21.2 C22.2",
}
NEW = {p.split(".")[0] for row in NETS.values() for p in row.split()} - {"U5"}
PINS = {"26", "43", "44", "45"}


def graph(pcb):
    names = {code: item[2] for code, item in named(pcb, "net").items()}
    need(len(names) == len(children(pcb, "net")) == len(set(names.values())), "net namespace")
    rows = set()
    for part in children(pcb, "footprint"):
        ref = prop(part, "Reference")
        for p in children(part, "pad"):
            if not p[1]:
                continue
            item = get(p, "net")
            need(names[item[1]] == item[2], "pad net")
            if not item[2].startswith("unconnected-"):
                rows.add((item[2], ref, p[1]))
    return rows


def geometry(footprint):
    item = copy.deepcopy(footprint)
    for key in ("MPN", "Datasheet"):
        for field in children(item, "property"):
            if field[1] == key:
                item.remove(field)
    if prop(item, "Reference") == "U5":
        for name in PINS:
            pad = named(item, "pad")[name]
            pad.remove(get(pad, "net"))
    return sx.dumps(item)


def retained(base, pcb):
    for field in ("general", "layers", "gr_rect", "setup"):
        need(get(base, field) == get(pcb, field), "board specification")
    old = refs(base, "footprint")
    new = refs(pcb, "footprint")
    need(
        len(old) == 64 and new.keys() == old.keys() | NEW and len(children(pcb, "footprint")) == 83,
        "inventory",
    )
    for ref, f in old.items():
        need(geometry(f) == geometry(new[ref]), "retained component")
    delta = {
        (net, *endpoint.split(".")) for net, group in NETS.items() for endpoint in group.split()
    }
    need(graph(pcb) == graph(base) | delta, "endpoint contract")
    need(not children(pcb, "zone") and not children(pcb, "arc"), "new copper kind")
    length = 0.0
    counts = {}
    for key in ("segment", "via"):
        original = children(base, key)
        current = children(pcb, key)
        need(current[: len(original)] == original, "retained copper")
        added = current[len(original) :]
        counts[key] = [len(original), len(added)]
        for item in added:
            name = named(pcb, "net")[get(item, "net")[1]][2]
            need(name in NETS, "unexpected copper net")
            if key == "segment":
                need(get(item, "width")[1] >= 0.125, "width")
                length += math.dist(get(item, "start")[1:], get(item, "end")[1:])
            else:
                need(
                    get(item, "drill")[1] == 0.3 and get(item, "size")[1] == 0.6, "plating geometry"
                )
    return dict(untouched=len(old), new=len(NEW), mm=round(length, 4), **counts)


def procurement(files, pcb, sheet, visible):
    catalog = layout.spec(visible)
    table = list(csv.DictReader(io.StringIO(files["bom.csv"].decode())))
    order = {r["reference"]: r for r in table}
    symbols = refs(sheet, "symbol")
    components = refs(pcb, "footprint")
    need(
        order.keys() == components.keys() == {k for k in symbols if not k.startswith("#")}
        and len(order) == len(table),
        "BOM inventory",
    )
    stock = list(csv.DictReader(io.StringIO(visible["baseline/bom.csv"].decode())))
    need(
        all(
            order[q["Reference"]]["mpn"] == q["MPN"]
            and order[q["Reference"]]["value"] == q["Value"]
            for q in stock
        ),
        "original BOM",
    )
    for ref, row in order.items():
        part = components[ref]
        spec = catalog[row["mpn"]]
        package = spec["footprint"].replace("SharedAVL:", "Dockwright:")
        need(
            row["manufacturer"] == spec["manufacturer"]
            and row["footprint"] == package == part[1] == prop(symbols[ref], "Footprint"),
            "package identity",
        )
        for key in ("MPN", "Value"):
            need(row[key.lower()] == prop(part, key) == prop(symbols[ref], key), "identity")
        need(get(part, "path")[1] == "/" + str(get(symbols[ref], "uuid")[1]), "cross-probe")
    expect = {
        "R27": "RC0603FR-0766K5L",
        "U11": "TPS2553DBVR-1",
        "J7": "B2B-XH-A(LF)(SN)",
        "U12": "TLV3012BIDBVR",
        "U13": "TLV3012BIDBVR",
        "R28": order["R25"]["mpn"],
        "R29": order["R26"]["mpn"],
        "C19": order["C17"]["mpn"],
        "C20": order["C18"]["mpn"],
        "C21": order["C17"]["mpn"],
        "C22": order["C17"]["mpn"],
    }
    need(all(order[k]["mpn"] == v for k, v in expect.items()), "part selection")
    for i, value in enumerate(window.OHMS, 30):
        need(catalog[order[f"R{i}"]["mpn"]]["primary_param"] == f"{value} ohm", "window circuit")
    return dict(fitted=len(order), distinct=len({r["mpn"] for r in table}))


def inspect(files, visible):
    need(set(files) == set(layout.FILES), "package")
    need(
        json.loads(files["ports.json"])
        == {
            "charger_ref": "J1",
            "host_ref": "J2",
            "aux_ref": "J3",
            "sys_ref": "J4",
            "service_ref": "J5",
            "accessory_ref": "J6",
            "accessory2_ref": "J7",
        },
        "ports",
    )
    need(all(visible["baseline/" + k] == files[k] for k in layout.RAW), "library")
    project = json.loads(visible["baseline/hub.kicad_pro"])
    project["meta"]["filename"] = "board.kicad_pro"
    need(project == json.loads(files["board.kicad_pro"]), "rule relaxation")
    fw = produce.firmware(
        {k: Path(exercise.__file__).with_name(k).read_bytes() for k in ("hub.c", "hub.h")}
    )
    need(all(files[k] == v for k, v in fw.items()), "firmware")
    base = sx.loads(visible["baseline/hub.kicad_pcb"].decode())
    pcb = sx.loads(files["board.kicad_pcb"].decode())
    sheet = sx.loads(files["board.kicad_sch"].decode())
    preserved = retained(base, pcb)
    buying = procurement(files, pcb, sheet, visible)
    endpoints = sorted(graph(pcb))
    return dict(
        **preserved,
        **buying,
        connections=len(endpoints),
        pinout=digest(json.dumps(endpoints).encode()),
        files={k: digest(v) for k, v in files.items()},
    )


def reconcile(summary, base, board, controller, prior):
    need(
        [i["version"] for i in base] == [i["version"] for i in board] == ["9.0.8", "10.0.8"],
        "both versions",
    )
    for previous, row in zip(base, board, strict=True):
        need(
            row["errors"] == previous["errors"] and row["drc"]["error"] == previous["drc"]["error"],
            "added DRC",
        )
        need(
            row["refilled"] and row["opens"] == row["parity"] == 0 and not row["erc"]["error"],
            "connectivity",
        )
        need(
            row["components"] == summary["fitted"]
            and row["connections"] == summary["connections"]
            and row["pinout"] == summary["pinout"],
            "netlist",
        )
        expected = sorted(x.replace(".", "_") + ".gbr" for x in native.LAYERS.split(","))
        need(row["gerbers"] == expected and row["excellon"] > 0, "manufacturing files")
    need(
        not board[0]["errors"] and board[1]["drc"]["error"] == {"hole_clearance": 8},
        "cross-version scope",
    )
    need(
        controller["switches"]
        == {key: [key == "11", key == "11", key != "11"] for key in ("00", "01", "10", "11")},
        "sensor",
    )
    need(
        {k: v["normalized"] for k, v in controller["results"].items()}
        == {k: v["output"] for k, v in prior.items()},
        "behavior",
    )
    return dict(
        parts=summary["fitted"],
        pins=summary["connections"],
        gerbers=len(board[0]["gerbers"]),
        tracked=pin(summary["files"]),
        open_nets=0,
        ki9_errors=0,
        ki10_inherited=len(board[1]["errors"]),
        firmware_frames=sum(item["frames"] for item in prior.values()),
        production_approved=False,
    )
