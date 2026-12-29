"""Regenerate the report-only fixed-courtyard outlines from a complete five-board run."""

import argparse
import json
from pathlib import Path

from shapely import box

from copperloop.board import read_board
from copperloop.eco.paired.protocols import PERSISTENCE, registry
from copperloop.placement.board import courtyard, footprint, parts


def outlines(root, order):
    movers = [courtyard(footprint(root, name)) for name in order.placement.refs]
    if not all(shape.equals(box(*shape.bounds)) for shape in movers):
        raise ValueError("Moving footprints must have rectangular courtyards")
    nearby = {}
    for name, shape in parts(root):
        if name in order.placement.refs or min(shape.distance(m) for m in movers) >= 4.2:
            continue
        if shape.geom_type != "Polygon" or shape.interiors or name in nearby:
            raise ValueError(f"Unexpected courtyard for {name}")
        nearby[name] = [[round(x, 6), round(y, 6)] for x, y in shape.exterior.coords[:-1]]
    return nearby


def geometry(folder):
    return {
        k: outlines(read_board(folder / k / "before.kicad_pcb"), order)
        for k, order in registry(PERSISTENCE).items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="The bench-* output directory")
    print(json.dumps(geometry(parser.parse_args().folder), sort_keys=True, indent=2))
