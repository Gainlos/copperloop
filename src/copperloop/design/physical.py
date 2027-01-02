"""KiCad-native evidence and strict readback of layout, procurement and signal graph."""

import csv
import json
import math
from collections import Counter
from hashlib import sha256
from itertools import pairwise

from ..assembly.verify import PCB, SCH, _netlist, _pcb_netlist
from ..board import child, children, kicad, read_board
from .contract import GRID, LOCATIONS, PITCH, PORTS, SIZE, mechanical, procurement
from .network import electrical, graph_key, problems
from .render import WIDTH, position
from .trace import repeated_mm


def execute(out):
    kicad("sch", "erc", "--format", "json", "--severity-all", "-o", "erc.json", SCH, cwd=out)
    kicad("sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml", SCH, cwd=out)
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--schematic-parity",
        "--format",
        "json",
        "--severity-all",
        "-o",
        "drc.json",
        PCB,
        cwd=out,
    )


def reports(out):
    erc = json.loads((out / "erc.json").read_bytes())
    drc = json.loads((out / "drc.json").read_bytes())
    if not erc["sheets"] or not all(
        isinstance(drc[k], list) for k in ("violations", "unconnected_items", "schematic_parity")
    ):
        raise ValueError("incomplete_reports")
    return dict(
        erc=dict(Counter(v["type"] for sheet in erc["sheets"] for v in sheet["violations"])),
        drc=dict(Counter(v["type"] for v in drc["violations"])),
        opens=len(drc["unconnected_items"]),
        parity=dict(Counter(v["type"] for v in drc["schematic_parity"])),
    )


def _segment(net, layer, a, b, width):
    return net, layer, tuple(sorted((tuple(a), tuple(b)))), width


def _geometry(root, data, *, legacy=False):
    edge = child(root, "gr_rect")
    outline = (
        tuple(child(edge, "start")[1:]) == position((0, 0))
        and tuple(child(edge, "end")[1:]) == position(SIZE)
        and child(edge, "layer")[1] == "Edge.Cuts"
    )
    protected = {
        "arc",
        "via",
        "zone",
        "gr_line",
        "gr_arc",
        "gr_poly",
        "gr_circle",
        "group",
        "gr_curve",
    }
    if any(children(root, k) for k in protected):
        outline = False
    tracks = Counter(
        _segment(
            child(t, "net")[1],
            child(t, "layer")[1],
            child(t, "start")[1:],
            child(t, "end")[1:],
            child(t, "width")[1],
        )
        for t in children(root, "segment")
    )
    requested = Counter(
        _segment(line["net"], line["layer"], position(a), position(b), WIDTH)
        for line in data["tracks"]
        for a, b in pairwise(line["points"])
    )
    length = sum(n * math.dist(*ends) for (_, _, ends, _), n in tracks.items())
    positions = LOCATIONS | data["place"]
    placement = True
    for fp in children(root, "footprint"):
        ref = {p[1]: p[2] for p in children(fp, "property")}["Reference"]
        if ref not in positions:
            placement = False
            continue
        x, y, axis = positions[ref]
        placement &= (
            tuple(child(fp, "at")[1:]) == position((x, y)) and child(fp, "layer")[1] == "F.Cu"
        )
        d = round(GRID * PITCH, 4)
        pads = children(fp, "pad")
        placement &= len(pads) == 2
        for pad in pads:
            offset = (0, 0) if pad[1] == "1" else ((d, 0) if axis == "H" else (0, d))
            placement &= (
                tuple(child(pad, "at")[1:]) == offset
                and str(pad[2]) == "thru_hole"
                and str(pad[3]) == "circle"
                and child(pad, "size")[1:] == [1.8, 1.8]
                and child(pad, "drill")[1:] == [0.9]
                and child(pad, "layers")[1:] == ["*.Cu", "*.Mask"]
            )
    extra = 0 if legacy else repeated_mm(tracks.elements())
    return dict(
        outline=outline,
        placement=placement,
        copper=tracks == requested and all(n == 1 for n in tracks.values()) and not extra,
        **({"repeated_mm": extra} if extra else {}),
        trace_mm=round(length, 6),
        segments=tracks.total(),
        mechanical=mechanical(data["place"]),
    )


def inspect(brief, data, out, *, _legacy=False):
    pcb_path = out / PCB
    pcb, pcb_pins = _pcb_netlist(pcb_path)
    sch, sch_pins = _netlist(out / "net.xml")
    locations = LOCATIONS | data["place"]
    expected = {
        ref: ("CL:" + ref[0] + "-" + loc[2], data["bom"].get(ref, "PORT"))
        for ref, loc in locations.items()
    }
    pins = {
        (ref, str(i)): name
        for ref, ends in (PORTS | data["netlist"]).items()
        for i, name in enumerate(ends, 1)
    }
    result = reports(out)
    result["geometry"] = _geometry(read_board(pcb_path), data, legacy=_legacy)
    result["saved_sha256"] = sha256(pcb_path.read_bytes()).hexdigest()
    result["pin_match"] = pins == pcb_pins == sch_pins
    result["component_match"] = expected == pcb == sch
    with (out / "bom.csv").open("r", encoding="ascii", newline="") as f:
        bom = list(csv.reader(f))
    result["bom_match"] = bom == [
        ["reference", "stock_label"],
        *[list(row) for row in sorted(data["bom"].items())],
    ]
    result["purchase"] = procurement(data["bom"])
    task = None
    if result["pin_match"] and result["component_match"]:
        actual = {r: (pcb_pins[r, "1"], pcb_pins[r, "2"]) for r in pcb if r not in PORTS}
        task = electrical(brief, actual, {r: pcb[r][1] for r in actual})
    result["graph"] = graph_key(task) if task else None
    result["topology"] = problems(task) if task else ["unverified_pin_map"]
    return result, task


def gates(physical):
    geo = physical["geometry"]
    purchase = physical["purchase"]
    return dict(
        erc=not physical["erc"],
        drc=not (physical["drc"] or physical["opens"]),
        parity=not physical["parity"],
        netlist=physical["pin_match"] and physical["component_match"],
        geometry=geo["outline"] and geo["placement"] and geo["copper"],
        mechanical=not geo["mechanical"],
        topology=not physical["topology"],
        procurement=physical["bom_match"]
        and purchase["within_budget"]
        and not purchase["shortage"],
    )
