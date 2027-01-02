"""Extract the analog divider and bias network from the bound deliverable."""

import csv
import io
import json
import re

import sexpdata as sx

from ..blind.workorder import digest
from ..hubeco import layout, verify
from ..hubeco import runner as design
from ..revision import core
from . import cases


def value(label):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(k|u|n)?", label)
    cases.demand(match is not None, "value")
    return float(match[1]) * {None: 1, "k": 1000, "u": 1e-6, "n": 1e-9}[match[2]]


def extract(parent, project):
    record = design.load(parent / "v81")
    data = record["measured"]
    files = core._read_snapshot(project, data["summary"]["files"])
    board = sx.loads(files["board.kicad_pcb"].decode())
    nodes = sorted(verify.graph(board))
    xml = digest(json.dumps(nodes).encode())
    cases.demand(all(q["pinout"] == xml for q in data["submitted"]), "KiCad netlists")
    lookup = layout.refs(board, "footprint")
    table = {r["reference"]: r for r in csv.DictReader(io.StringIO(files["bom.csv"].decode()))}
    components = {}
    for ref, pins in cases.PINS.items():
        part = lookup[ref]
        pads = layout.named(part, "pad")
        cases.demand(
            len(pads) == len(pins)
            and [layout.get(pads[str(i + 1)], "net")[2] for i in range(len(pins))] == pins,
            "wiring",
        )
        if ref[0] in "CR":
            label = layout.prop(part, "Value")
            cases.demand(label == table[ref]["value"], "nominal")
            components[ref] = value(label)
    return dict(values=components, pinout=xml, project=data["summary"]["files"]["board.kicad_pcb"])
