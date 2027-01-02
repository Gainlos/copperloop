"""Rendering data from a locally bound snapshot only. Do not distribute upstream CAD."""

import csv
import io

import sexpdata as sx

from ..hubeco.layout import children, get, named, refs
from ..transferlab.contract import need
from .safeguard import SOURCES


def map_data(files, stats):
    board = sx.loads(files["board.kicad_pcb"].decode())
    nets = {i: q[2] for i, q in named(board, "net").items()}
    output = {}
    for kind in ("segment", "via"):
        rows = []
        for index, item in enumerate(children(board, kind)):
            key = nets[get(item, "net")[1]]
            added = index >= stats[kind][0]
            if kind == "segment":
                rows.append(
                    [
                        *get(item, "start")[1:],
                        *get(item, "end")[1:],
                        get(item, "width")[1],
                        get(item, "layer")[1],
                        key,
                        added,
                    ]
                )
            else:
                rows.append([*get(item, "at")[1:], get(item, "size")[1], key, added])
        need(len(rows) == sum(stats[kind]), "drawing")
        output[kind] = rows
    shapes = []
    for k, part in refs(board, "footprint").items():
        x, y = get(part, "at")[1:3]
        pads = []
        for p in children(part, "pad"):
            a, b = get(p, "at")[1:3]
            net = get(p, "net")[2] if children(p, "net") else ""
            pads.append(
                [round(x + a, 5), round(y + b, 5), *get(p, "size")[1:], net, p[1], str(p[3])]
            )
        shapes.append([k, x, y, k in SOURCES, pads])
    output["parts"] = shapes
    output["items"] = {
        r["reference"]: r
        for r in csv.DictReader(io.StringIO(files["bom.csv"].decode()))
        if r["reference"] in SOURCES
    }
    need(
        len(shapes) == stats["fitted"] and output["items"].keys() == SOURCES.keys(),
        "component count",
    )
    return output
