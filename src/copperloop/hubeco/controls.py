"""Bounded changes to known public files. The host runs no submitted source."""

import json

import sexpdata as sx

from ..transferlab.contract import need
from . import layout, verify


def alterations(files, visible):
    yield "baseline", {"board.kicad_pcb": visible["baseline/hub.kicad_pcb"]}
    yield "empty-port", {"ports.json": b"{}"}
    yield "older-code", {"hub.c": files["hub.c"].replace(b"SERVICE=1u<<4", b"SERVICE=1u<<13")}
    yield "order", {"bom.csv": files["bom.csv"].replace(b"RC0603FR-0766K5L", b"CRCW060336K5FKEA")}
    rules = json.loads(files["board.kicad_pro"])
    rules["board"]["design_settings"]["rules"]["min_hole_clearance"] = 0
    yield "rules", {"board.kicad_pro": json.dumps(rules).encode()}
    for name in ("shift", "disconnect", "loss", "extra-via", "width", "false-pad"):
        board = sx.loads(files["board.kicad_pcb"].decode())
        fps = layout.refs(board, "footprint")
        if name == "shift":
            layout.get(fps["J6"], "at")[1] += 1
        if name == "disconnect":
            board.remove(layout.children(board, "segment")[0])
        if name == "loss":
            board.remove(layout.children(board, "via")[1])
        if name == "extra-via":
            via = layout.children(board, "via")[-1]
            layout.get(via, "net")[1] = 5
        if name == "width":
            layout.get(layout.children(board, "segment")[-1], "width")[1] = 0.1
        if name == "false-pad":
            pad = layout.named(fps["U11"], "pad")["6"]
            layout.get(pad, "net")[1:] = [35, "SYS5"]
        yield name, {"board.kicad_pcb": layout.encoded(board)}


def run(files, visible):
    result = {}
    for name, change in alterations(files, visible):
        try:
            verify.inspect({**files, **change}, visible)
        except ValueError as exc:
            result[name] = str(exc)
        else:
            raise ValueError("undetected " + name)
    need(len(result) == 11, "inventory")
    return result
