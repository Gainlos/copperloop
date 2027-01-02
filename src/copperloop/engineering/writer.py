"""Render a P01 addition from the public kit only. No controls or verifier input."""

import csv
from itertools import pairwise

from ..assembly.schematic import draw_schematic, write_libraries
from ..assembly.verify import PCB, SCH, _pcb_netlist
from ..design import render
from ..design.contract import LOCATIONS, NETS, PORTS
from ..functional.fixture import _id
from ..stress.brief import STRESS


def merge(req, patch):
    fixed = req["existing"]
    if not patch:
        return fixed
    return dict(
        netlist=fixed["netlist"] | patch["netlist"] | {"J3": ["B", "GND"]},
        bom=fixed["bom"] | patch["bom"],
        place=fixed["place"] | patch["place"] | {"J3": req["ports"]["J3"]},
        tracks=fixed["tracks"] + patch["tracks"],
    )


def create(req, patch, folder):
    original = req["existing"]
    if not patch:
        render.create(STRESS, original, folder)
        return
    base, _ = render.compile_design(STRESS, original)
    layout = merge(req, patch)
    poses = LOCATIONS | layout["place"]
    pins = PORTS | layout["netlist"]
    packages = {ref: ref[0] + "-" + pos[2] for ref, pos in poses.items()}
    extra = ("R3", "C3", "J3")
    bill = layout["bom"] | {"J3": "PORT"}
    parts = [(r, bill.get(r, "PORT"), *pins[r]) for r in (*PORTS, *sorted(original["bom"]), *extra)]
    lines = [
        render._footprint(ref, bill[ref], packages[ref], poses[ref], pins[ref]) for ref in extra
    ]
    for i, line in enumerate(patch["tracks"]):
        for j, (start, end) in enumerate(pairwise(line["points"])):
            track_id = _id(f"aux/{i}/{j}")
            lines.append(
                f"(segment (start {render.xy(start)}) (end {render.xy(end)}) (width {render.WIDTH}) "
                f'(layer "{line["layer"]}") (net {NETS.index(line["net"]) + 1}) {track_id})'
            )
    pcb = base.rstrip()[:-1] + ("\n".join(lines) + "\n)\n").encode()
    (folder / PCB).write_bytes(pcb)
    (folder / SCH).write_bytes(draw_schematic(STRESS.key, parts, packages))
    with (folder / "bom.csv").open("x", encoding="ascii", newline="") as stream:
        csv.writer(stream).writerows([["reference", "stock_label"], *sorted(bill.items())])
    write_libraries(pcb, folder)


def match(folder, layout, extracted):
    values, connections = _pcb_netlist(folder / PCB)
    all_pins = PORTS | layout["netlist"]
    expected = {
        ref: ("CL:" + ref[0] + "-" + pose[2], layout["bom"].get(ref, "PORT"))
        for ref, pose in (LOCATIONS | layout["place"]).items()
    }
    intended = {
        (r, str(i)): signal for r, pins in all_pins.items() for i, signal in enumerate(pins, 1)
    }
    wanted = layout["bom"] | ({"J3": "PORT"} if "J3" in all_pins else {})
    with (folder / "bom.csv").open(encoding="ascii", newline="") as stream:
        rows = list(csv.reader(stream, strict=True))
    return dict(
        netlist=values == extracted["values"] == expected
        and connections == extracted["pins"] == intended,
        manifest=rows
        == [["reference", "stock_label"], *[list(row) for row in sorted(wanted.items())]],
    )
