"""Isolate semantic, archive and native connectivity failures."""

import copy

import sexpdata as sx

from ..hubeco import layout as l
from ..transferlab.contract import need
from . import readback

BOARD = "board.kicad_pcb"
SCHEMA = "board.kicad_sch"


def opened(files):
    doc = sx.loads(files[BOARD].decode())
    (net,) = [x[1] for x in l.children(doc, "net") if x[2] == "LED_K"]
    lost = [x for x in l.children(doc, "segment") if l.get(x, "net")[1] == net]
    need(lost, "no return")
    for x in lost:
        doc.remove(x)
    return {**files, BOARD: l.encoded(doc)}


def mutations(base):
    yield "extra", {**base, "unknown.csv": b""}
    key = "board.kicad_pro"
    yield "rule", {**base, key: base[key].replace(b'"min_clearance": 0.2', b'"min_clearance": 0.1')}
    yield (
        "missing_connector",
        {
            **base,
            "bom.csv": b"".join(
                r for r in base["bom.csv"].splitlines(True) if not r.startswith(b"J3,")
            ),
        },
    )
    yield "duplicate", {**base, "bom.csv": base["bom.csv"].replace(b"R21,", b"R20,")}
    doc = sx.loads(base[BOARD].decode())
    for tag in ("value", "part", "pin_order", "probe", "empty_zone", "placement"):
        pcb = copy.deepcopy(doc)
        refs = l.refs(pcb, "footprint")
        if tag in ("value", "part"):
            if tag == "value":
                l.named(refs["R21"], "property")["Value"][2] = "453k"
            else:
                l.named(refs["R21"], "property")["MPN"][2] = "RC0603FR-07453KL"
        elif tag == "pin_order":
            pins = l.children(refs["J2"], "pad")
            a, b = [l.get(next(x for x in pins if x[1] == s), "net") for s in ("1", "2")]
            a[1:], b[1:] = b[1:], a[1:]
        elif tag == "probe":
            dst, src = [l.get(l.children(refs[ref], "pad")[0], "net") for ref in ("TP4", "TP6")]
            dst[1:] = src[1:]
        elif tag == "empty_zone":
            zone = l.children(pcb, "zone")[0]
            for x in l.children(zone, "filled_polygon"):
                zone.remove(x)
        else:
            l.get(refs["TP5"], "at")[1] += 1
        yield tag, {**base, BOARD: l.encoded(pcb)}
    sch = sx.loads(base[SCHEMA].decode())
    l.named(l.refs(sch, "symbol")["R21"], "property")["MPN"][2] = "RC0603FR-07453KL"
    yield "drawing", {**base, SCHEMA: l.encoded(sch)}


def run(files, items):
    results = {}
    readback.inspect(files, items)
    for label, edited in mutations(files):
        need(files != edited, "no change")
        try:
            readback.inspect(edited, items)
        except ValueError as e:
            results[label] = str(e)
        else:
            raise ValueError("accepted " + label)
    return results
