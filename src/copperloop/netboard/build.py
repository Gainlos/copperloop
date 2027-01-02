"""Rewire the three editable threshold terminals of the v89 KiCad fixture.

The caller authenticates the source snapshot. Material changes reuse the v89
library writer. Only nets that lose or acquire a terminal can be rerouted.
"""

import math

import sexpdata as sx

from ..hubeco import layout
from ..leverboard import build as fixture
from ..leverboard import parts
from ..leverlab import fixture as values
from ..transferlab.contract import need

PCB = "board.kicad_pcb"
SCHEMATIC = "board.kicad_sch"

# (reference, physical pin, label x and y in 50 mil grid units, choices)
TERMINALS = (
    ("R4", 1, 96, 44, ("V5", "HIGH", "V12")),
    ("R7", 2, 134, 68, ("GND", "LOW")),
    ("R6", 1, 96, 68, ("V5", "V12")),
)
ORDER = ("LOW", "HIGH", "V12", "V5", "GND")


def _changes(topology):
    need(isinstance(topology, (tuple, list)) and len(topology) == 3, "topology")
    edits = {}
    for (ref, pin, x, y, options), target in zip(TERMINALS, topology, strict=True):
        need(type(target) is str and target in options, "terminal")
        original = parts.NETS[ref][pin - 1]
        if original != target:
            edits[ref, pin] = (original, target, (round(x * 1.27, 4), round(y * 1.27, 4)))
    return edits


def _schematic(blob, edits):
    sheet = sx.loads(blob.decode())
    labels = layout.children(sheet, "global_label")
    for old, new, at in edits.values():
        matches = [node for node in labels if tuple(layout.get(node, "at")[1:3]) == at]
        need(len(matches) == 1 and matches[0][1] == old, "label")
        matches[0][1] = new
    return layout.encoded(sheet)


def _pads(board, edits):
    """Check every source pin before using its location as a route endpoint."""
    sites = layout.refs(board, "footprint")
    need(
        sites.keys() == parts.NETS.keys()
        and len(layout.children(board, "footprint")) == len(sites),
        "footprints",
    )
    nets = layout.named(board, "net")
    codes = {node[2]: number for number, node in nets.items() if number}
    need(
        len(codes) == 8 and set(codes) == {net for row in parts.NETS.values() for net in row},
        "nets",
    )
    groups = {name: set() for name in codes}
    for ref, names in parts.NETS.items():
        pins = layout.named(sites[ref], "pad")
        need(len(pins) == len(names) == len(layout.children(sites[ref], "pad")), "pad count")
        for pin, old in enumerate(names, 1):
            need(str(pin) in pins, "pad number")
            node = layout.get(pins[str(pin)], "net")
            need(node[1:] == [codes[old], old], "source wiring")
            if (ref, pin) in edits:
                new = edits[ref, pin][1]
                node[1:] = [codes[new], new]
            groups[node[2]].add(f"{ref}.{pin}")
    return codes, groups


def _route(board, edits):
    codes, groups = _pads(board, edits)
    if not edits:
        return
    affected = {name for old, new, _ in edits.values() for name in (old, new)}
    remove = {codes[name] for name in affected}
    for kind in ("segment", "via"):
        for node in layout.children(board, kind):
            if layout.get(node, "net")[1] in remove:
                board.remove(node)
    panel = fixture.Dual(board)
    for net in ORDER:
        if net not in affected:
            continue
        todo = groups[net]
        live = {min(todo)}
        todo -= live
        width = 0.30 if net in ("V12", "V5", "GND") else 0.22
        while todo:
            _, left, right = min(
                (math.dist(panel.pads[a][1], panel.pads[b][1]), a, b) for a in live for b in todo
            )
            panel.join(left, right, width)
            live.add(right)
            todo.remove(right)


def generate(source_files, stock, design, topology):
    """Return the six editable files, starting from v89 probe 3.

    Design values are (R1, R4, R6) in ohms. The routing choice is the ordered
    tuple of nets at R4 pin 1, R7 pin 2 and R6 pin 1. The output must still
    undergo independent netlist readback and native DRC.
    """
    edits = _changes(topology)
    need(
        isinstance(design, (list, tuple))
        and len(design) == 3
        and all(type(n) is int for n in design),
        "resistors",
    )
    values.values(design)
    need(
        isinstance(source_files, dict)
        and PCB in source_files
        and all(type(blob) is bytes for blob in source_files.values()),
        "source",
    )
    raw = source_files[PCB]
    need(fixture.project(raw, stock, values.PROBES[2]) == source_files, "source fixture")
    files = fixture.project(raw, stock, design)
    board = sx.loads(files[PCB].decode())
    _route(board, edits)
    if edits:
        files[PCB] = layout.encoded(board)
        files[SCHEMATIC] = _schematic(files[SCHEMATIC], edits)
    return files
