"""Two-layer geometry audit of an already refilled, saved KiCad 9 board.

A gap is the projected segment centerline outside the opposite GND zone fill.
Trace projections include round ends but not pads, drills or vias. Crossings
are centerline intersections (endpoints for collinear spans). These diagnostics
neither certify electrical return paths nor replace a fresh native refill.
"""

import math
from collections import Counter, defaultdict

import sexpdata as sx
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from ..hubeco.layout import children, get, require

LAYERS = {"F.Cu": "B.Cu", "B.Cu": "F.Cu"}
WATCH = ("SW", "SWL", "BST")


def _xy(node):
    x, y = node[1:]
    require(math.isfinite(x) and math.isfinite(y), "coordinate")
    return x, y


def _ground(board, nets):
    pieces = defaultdict(list)
    for zone in children(board, "zone"):
        if nets.get(get(zone, "net")[1]) != "GND":
            continue
        require(get(zone, "net_name")[1] == "GND", "ground net")
        for fill in children(zone, "filled_polygon"):
            layer = get(fill, "layer")[1]
            require(layer in LAYERS and layer == get(zone, "layer")[1], "ground layer")
            shell = Polygon([_xy(pt) for pt in children(get(fill, "pts"), "xy")])
            # KiCad 9 links cutouts to the outer contour with doubled slits.
            shape = shell if shell.is_valid else shell.buffer(0)
            require(shape.is_valid and shape.area > 0, "empty fill")
            pieces[layer].append(shape)
    return {layer: unary_union(v) for layer, v in pieces.items()}


def _points(shape):
    if shape.is_empty:
        return
    if shape.geom_type == "Point":
        yield shape.coords[0]
    elif shape.geom_type == "LineString":
        yield shape.coords[0]
        yield shape.coords[-1]
    else:
        for item in shape.geoms:
            yield from _points(item)


def inspect(raw: bytes):
    board = sx.loads(raw.decode())
    require(str(board[0]) == "kicad_pcb" and get(board, "version")[1] == 20241229, "KiCad 9 board")
    require(not children(board, "arc"), "unsupported curved tracks")
    rows = children(board, "net")
    nets = {row[1]: row[2] for row in rows}
    require(len(nets) == len(rows) == len(set(nets.values())), "net table")

    def name(node):
        index = get(node, "net")[1]
        require(index in nets and nets[index], "unassigned conductor")
        return nets[index]

    fill = _ground(board, nets)
    vias = Counter(name(v) for v in children(board, "via"))
    traces = defaultdict(list)
    for seg in children(board, "segment"):
        layer = get(seg, "layer")[1]
        width = get(seg, "width")[1]
        require(layer in LAYERS and math.isfinite(width) and width > 0, "trace")
        path = LineString([_xy(get(seg, key)) for key in ("start", "end")])
        require(path.length > 0, "zero trace")
        traces[name(seg), layer].append((path, width))
    axes = {k: unary_union([path for path, _ in v]) for k, v in traces.items()}
    copper = {
        k: unary_union([path.buffer(w / 2, quad_segs=32) for path, w in v])
        for k, v in traces.items()
    }
    out = {}
    for net in WATCH:
        spans = defaultdict(set)
        areas = defaultdict(float)
        lengths = {}
        gaps = []
        for layer, other in LAYERS.items():
            key = net, layer
            lengths[layer] = math.fsum(path.length for path, _ in traces.get(key, ()))
            if key not in axes:
                continue
            require(other in fill, "missing opposite GND fill")
            gaps.extend(path.difference(fill[other]).length for path, _ in traces[key])
            for pair in axes:
                label, side = pair
                if side != other or label in (net, "GND"):
                    continue
                for x, y in _points(axes[key].intersection(axes[pair])):
                    spans[label].add((round(x, 6), round(y, 6)))
                area = copper[key].intersection(copper[pair]).area
                if area > 0:
                    areas[label] += area
        length = math.fsum(lengths.values())
        require(length > 0, "missing track " + net)
        out[net] = dict(
            length_mm=round(length, 6),
            gap_mm=round(math.fsum(gaps), 6),
            back_mm=round(lengths["B.Cu"], 6),
            vias=vias[net],
            crossings={k: [list(p) for p in sorted(v)] for k, v in sorted(spans.items())},
            overlap_mm2={k: round(v, 6) for k, v in sorted(areas.items()) if round(v, 6) > 0},
        )
    return out
