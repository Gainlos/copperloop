"""Compile the participant language to a private KiCad project. All text is validated."""

import csv
from itertools import pairwise

from ..assembly.schematic import _uuid, draw_schematic, write_libraries
from ..assembly.verify import PCB, SCH
from ..functional.fixture import _id
from .contract import GRID, LOCATIONS, NETS, PITCH, PORTS, SIZE, validate

ORIGIN = (90, 80)
WIDTH = 0.4
HEADER = """(kicad_pcb (version 20240108) (generator "copperloop")
  (general (thickness 1.6)) (paper "A4")
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal)
    (36 "B.SilkS" user "B.Silkscreen") (37 "F.SilkS" user "F.Silkscreen")
    (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (49 "F.Fab" user))
  (setup (pad_to_mask_clearance 0))
  (net 0 "")"""


def position(point):
    return tuple(
        round(origin + GRID * offset, 4) for origin, offset in zip(ORIGIN, point, strict=True)
    )


def xy(point):
    return " ".join(map(str, position(point)))


def _footprint(ref, value, pkg, location, connections):
    x, y, axis = location
    text = [
        f'(footprint "CL:{pkg}" (layer "F.Cu") {_id(ref)} (at {xy((x, y))}) (path "/{_uuid(ref)}")',
    ]
    for name, label, offset in [("Reference", ref, -1.9), ("Value", value, 1.9)]:
        text.append(
            f'(property "{name}" "{label}" (at 0 {offset}) (layer "F.Fab") '
            f"{_id(ref + name)} (effects (font (size 1 1) (thickness 0.15))))"
        )
    # Otherwise KiCad creates random property UUIDs on every save, making
    # byte-level comparison across local and separate verifiers impossible.
    for name in ("Datasheet", "Description"):
        text.append(
            f'(property "{name}" "" (at 0 0) (layer "F.Fab") (hide yes) '
            f"{_id(ref + name)} (effects (font (size 1.27 1.27))))"
        )
    text.append("(attr through_hole)")
    for i, net in enumerate(connections, 1):
        d = round((i - 1) * PITCH * GRID, 4)
        a, b = (d, 0) if axis == "H" else (0, d)
        text.append(
            f'(pad "{i}" thru_hole circle (at {a} {b}) (size 1.8 1.8) (drill 0.9) '
            f'(layers "*.Cu" "*.Mask") (net {NETS.index(net) + 1} "{net}") {_id(f"{ref}/{i}")})'
        )
    return "\n  ".join(text) + ")"


def compile_design(brief, data, *, ports=PORTS, locations=LOCATIONS):
    validate(data)
    devices = [(ref, "PORT", *nets) for ref, nets in ports.items()]
    devices.extend((ref, data["bom"][ref], *nets) for ref, nets in sorted(data["netlist"].items()))
    place = locations | data["place"]
    packages = {ref: ref[0] + "-" + loc[2] for ref, loc in place.items()}
    sch = draw_schematic(brief.key, devices, packages)
    lines = [HEADER]
    lines.extend(f'(net {i} "{net}")' for i, net in enumerate(NETS, 1))
    lines.append(
        f'(gr_rect (start {xy((0, 0))}) (end {xy(SIZE)}) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts") {_id("edge")})'
    )
    for ref, value, a, b in devices:
        lines.append(_footprint(ref, value, packages[ref], place[ref], (a, b)))
    for i, track in enumerate(data["tracks"]):
        for j, (p, q) in enumerate(pairwise(track["points"])):
            lines.append(
                f'(segment (start {xy(p)}) (end {xy(q)}) (width {WIDTH}) (layer "{track["layer"]}") '
                f"(net {NETS.index(track['net']) + 1}) {_id(f'track/{i}/{j}')})"
            )
    return ("\n".join(lines) + "\n)\n").encode(), sch


def create(brief, data, out):
    pcb, sch = compile_design(brief, data)
    (out / PCB).write_bytes(pcb)
    (out / SCH).write_bytes(sch)
    with (out / "bom.csv").open("x", encoding="ascii", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["reference", "stock_label"])
        writer.writerows(sorted(data["bom"].items()))
    write_libraries(pcb, out)
