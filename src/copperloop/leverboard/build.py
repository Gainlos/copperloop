"""Freeze sites once and compute a two-layer spanning tree per net."""

import math
from collections import defaultdict

import sexpdata as sx

from ..blind.workorder import canonical
from ..hubeco import layout, traces
from ..transferlab.contract import need
from . import parts, sheet


class Dual(traces.Panel):
    def obstacles(self, net, width):
        walls, holes = super().obstacles(net, width)
        need(traces.LAYERS[0] == "F.Cu" and traces.LAYERS[-1] == "B.Cu", "layers")
        walls[1:-1] = True
        return walls, holes


def pro():
    rules = dict(
        min_clearance=0.2,
        min_copper_edge_clearance=0.5,
        min_track_width=0.2,
        min_hole_clearance=0.25,
        min_hole_to_hole=0.25,
        min_through_hole_diameter=0.2,
        min_via_annular_width=0.1,
        min_via_diameter=0.5,
        min_text_height=0.75,
        min_text_thickness=0.1,
    )
    default = dict(name="Default", clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3)
    return canonical(
        dict(
            meta=dict(filename="board.kicad_pro", version=3),
            board=dict(design_settings=dict(rules=rules, meta=dict(version=2))),
            net_settings=dict(classes=[default], meta=dict(version=4)),
        )
    )


def paths(blob):
    board = sx.loads(blob.decode())
    panel = Dual(board)
    groups = defaultdict(list)
    for ref, nets in parts.NETS.items():
        for i, net in enumerate(nets, 1):
            groups[net].append(f"{ref}.{i}")
    records = []
    for label in ("LOW", "SENSE", "HIGH", "LEVER", "BRAKE", "V12", "V5", "GND"):
        width = 0.30 if label in ("V12", "V5", "GND") else 0.22
        remaining = set(groups[label])
        active = {min(remaining)}
        remaining -= active
        while remaining:
            _, a, b = min(
                (math.dist(panel.pads[a][1], panel.pads[b][1]), a, b)
                for a in active
                for b in remaining
            )
            path = panel.join(a, b, width)
            need(all(z in (0, len(traces.LAYERS) - 1) for _, _, z in path), "illegal layer")
            records.append([label, a, b, len(path)])
            remaining.remove(b)
            active.add(b)
    return layout.encoded(board), records


def project(pcb, stock, design):
    items = parts.build(stock, design)
    board = sx.loads(pcb.decode())
    refs = layout.refs(board, "footprint")
    for ref, item in items.items():
        fields = layout.named(refs[ref], "property")
        fields["MPN"][2] = item["mpn"]
        fields["Manufacturer"][2] = item["manufacturer"]
        fields["Value"][2] = item["value"]
        layout.get(refs[ref], "path")[1] = "/" + sheet.uid(ref)
    return {
        **sheet.render(items),
        "board.kicad_pcb": layout.encoded(board),
        "board.kicad_pro": pro(),
        "bom.csv": parts.bom(items),
    }
