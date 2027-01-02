"""Single-edit negatives derived from an accepted saved project."""

import copy

import sexpdata as sx

from ..hubeco import layout as l
from ..transferlab.contract import need
from . import readback


def mutations(base):
    board = "board.kicad_pcb"
    schema = "board.kicad_sch"
    yield "count", {**base, "extra.csv": b""}
    yield (
        "rule",
        {
            **base,
            "board.kicad_pro": base["board.kicad_pro"].replace(
                b'"min_clearance": 0.2', b'"min_clearance": 0.1'
            ),
        },
    )
    yield "inventory", {**base, "bom.csv": base["bom.csv"].replace(b"R1,", b"R2,", 1)}
    doc = sx.loads(base[board].decode())
    for name, key, value in (
        ("wrong_stock", "MPN", "another"),
        ("incorrect_value", "Value", "0"),
        ("manufacturer", "Manufacturer", "other"),
    ):
        altered = copy.deepcopy(doc)
        l.named(l.refs(altered, "footprint")["R4"], "property")[key][2] = value
        yield name, {**base, board: l.encoded(altered)}
    edited = copy.deepcopy(doc)
    pins = l.children(l.refs(edited, "footprint")["U1"], "pad")
    low, sense = [l.get(next(n for n in pins if n[1] == s), "net") for s in ("2", "3")]
    low[1:], sense[1:] = sense[1:], low[1:]
    yield "opposite_inputs", {**base, board: l.encoded(edited)}
    other = copy.deepcopy(doc)
    other.remove(l.children(other, "segment")[0])
    yield "cut_trace", {**base, board: l.encoded(other)}
    sch = sx.loads(base[schema].decode())
    l.named(l.refs(sch, "symbol")["R4"], "property")["MPN"][2] = "other"
    yield "schematic", {**base, schema: l.encoded(sch)}
    yield "library", {**base, "Sense.kicad_sym": base["Sense.kicad_sym"] + b"\n"}


def run(files, stock):
    readback.inspect(files, stock, files)
    results = {}
    for name, altered in mutations(files):
        need(files != altered, "no change")
        try:
            readback.inspect(altered, stock, files)
        except ValueError as e:
            results[name] = str(e)
        else:
            raise ValueError("accepted " + name)
    return results
