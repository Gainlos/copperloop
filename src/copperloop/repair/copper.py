"""Reconstruct plated-pad connectivity in the public P01 two-layer grammar."""

from dataclasses import dataclass
from itertools import combinations, pairwise, product

from shapely import LineString, Point

from ..design.contract import LAYERS, PORTS, endpoints
from ..engineering.writer import merge

# Public mechanical instructions in P01. KiCad remains authoritative on DRC.
PAD_RADIUS = 0.9
TRACE_RADIUS = 0.2
CLEARANCE = 0.2
MAX_SEGMENTS = 128
MAX_MM = 80
EPS = 1e-8


@dataclass(frozen=True)
class Copper:
    net: str
    layer: str | None
    shape: Point | LineString
    radius: float
    pin: str | None = None


def _objects(req, patch):
    board = merge(req, patch)
    for ref, nets in (PORTS | board["netlist"]).items():
        location = (req["ports"] | board["place"])[ref]
        for i, (net, center) in enumerate(zip(nets, endpoints(*location), strict=True), 1):
            yield Copper(net, None, Point(center), PAD_RADIUS, f"{ref}.{i}")
    for line in board["tracks"]:
        for a, b in pairwise(line["points"]):
            yield Copper(line["net"], line["layer"], LineString([a, b]), TRACE_RADIUS)


def _islands(copper, grid):
    """Group pins by actual copper contact. A bare layer crossing has no via."""
    parent = list(range(len(copper)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for (i, a), (j, b) in combinations(enumerate(copper), 2):
        if a.net != b.net or (a.layer and b.layer and a.layer != b.layer):
            continue
        if a.shape.distance(b.shape) * grid <= a.radius + b.radius + EPS:
            parent[root(i)] = root(j)
    groups = {}
    for i, obj in enumerate(copper):
        if obj.pin:
            groups.setdefault(obj.net, {}).setdefault(root(i), []).append(obj)
    return [(net, list(v.values())) for net, v in groups.items() if len(v) > 1]


def _paths(a, b):
    start, end = (tuple(map(int, obj.shape.coords[0])) for obj in (a, b))
    x, y = start
    u, v = end
    if x == u or y == v or abs(x - u) == abs(y - v):
        yield [start, end]
    if x != u and y != v:
        yield [start, (x, v), end]
        yield [start, (u, y), end]


def _clear(net, layer, path, copper, grid):
    for obj in copper:
        if obj.layer and obj.layer != layer:
            continue
        separation = path.distance(obj.shape) * grid - TRACE_RADIUS - obj.radius
        if obj.net != net:
            if separation < CLEARANCE - EPS:
                return False
        elif separation <= EPS:
            # Only join our own net at the selected endpoints. No retracing.
            if path.intersection(obj.shape).length > EPS:
                return False
            if not any(
                Point(end).distance(obj.shape) <= EPS for end in (path.coords[0], path.coords[-1])
            ):
                return False
    return True


def bridge(req, patch):
    copper = list(_objects(req, patch))
    grid = req["grid_mm"]
    islands = _islands(copper, grid)
    stats = dict(paths_examined=0, paths_feasible=0)
    if len(islands) != 1 or len(islands[0][1]) != 2:
        return None, stats
    net, groups = islands[0]
    if net not in (patch["netlist"]["R3"][0], "B", "GND"):
        return None, stats
    length = sum(LineString(line["points"]).length for line in patch["tracks"]) * grid
    segments = sum(len(line["points"]) - 1 for line in patch["tracks"])
    stats.update(
        net=net,
        original_mm=round(length, 6),
        islands=[sorted(obj.pin for obj in group) for group in groups],
    )
    options = []
    for a, b in product(*groups):
        if not any(p.pin.split(".")[0] in {"J3", "R3", "C3"} for p in (a, b)):
            continue
        for points, layer in product(_paths(a, b), LAYERS):
            stats["paths_examined"] += 1
            path = LineString(points)
            added = path.length * grid
            if segments + len(points) - 1 > MAX_SEGMENTS or length + added > MAX_MM + EPS:
                continue
            if _clear(net, layer, path, copper, grid):
                options.append((round(added, 9), len(points), layer, points, a.pin, b.pin))
    if not options:
        return None, stats
    added, _, layer, points, a, b = min(options)
    stats.update(paths_feasible=len(options), added_mm=round(added, 6), endpoints=[a, b])
    return {"net": net, "layer": layer, "points": [list(pt) for pt in points]}, stats
