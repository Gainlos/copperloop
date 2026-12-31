"""v0.9.3 open-interior obstacle map representation and solver."""

from itertools import pairwise

import numpy as np
from shapely import (
    LineString,
    Point,
    Polygon,
    STRtree,
    box,
    normalize,
    transform,
    union_all,
)

from ..return_path.geometry import restore, rings
from .board import bend_count, path_for
from .spatial import candidates, obstacles

RULE = (
    "Test each blocked polygon independently. Boundary contact is allowed. "
    "Do not merge polygons before testing. KiCad DRC is authoritative."
)

# Clip just beyond the window so an artificial cut cannot create a legal edge.
GUARD_MM = 0.01
NM = 1_000_000


def _nm(geometry):
    # The source and JSON use six decimal places in mm. Exact integer-valued
    # coordinates avoid spurious contact lengths on collinear 45-degree segments.
    return transform(geometry, lambda xy: np.rint(xy * NM))


def _polygon(item):
    """Reject malformed input instead of silently turning an obstacle into free space."""
    if not item:
        raise ValueError("Empty blocked polygon")
    shape = _nm(Polygon(item[0], item[1:]))
    if not shape.is_valid or shape.is_empty or shape.area <= 0:
        raise ValueError("Invalid blocked polygon")
    return shape


class BlockedMap:
    """Precomputed valid polygons, boundaries, and spatial index for repeated interior queries."""

    def __init__(self, blocked):
        polys = [_polygon(item) for item in blocked]
        self.polys = polys
        self.boundaries = [p.boundary for p in polys]
        self.tree = STRtree(polys)

    def contains(self, point: Point) -> bool:
        return bool(len(self.tree.query(_nm(point), predicate="within")))

    def interior_length(self, line: LineString) -> float:
        line = _nm(line)
        overlaps = []
        for idx in self.tree.query(line, predicate="intersects"):
            poly = self.polys[idx]
            hit = line.intersection(poly)
            if hit.is_empty or hit.length <= 0:
                continue
            inside = hit.difference(self.boundaries[idx])
            if inside.length > 0:
                overlaps.append(inside)
        if not overlaps:
            return 0.0
        if len(overlaps) == 1:
            return float(overlaps[0].length / NM)
        return float(union_all(overlaps).length / NM)


def _pack(serialized):
    """Compress overlap only if no common boundary becomes an interior seam.

    For two polygons the only points a closed union could incorrectly add to
    their open interiors are on BOTH boundaries. Keep them separate whenever
    the union would swallow such a point. Use a deterministic order.
    """
    parts = []
    for shape in sorted(map(_polygon, serialized), key=lambda p: -p.area):
        separate = []
        for other in parts:
            if shape.intersects(other):
                trial = shape.union(other)
                common = shape.boundary.intersection(other.boundary)
                if trial.geom_type == "Polygon" and (
                    common.is_empty or trial.boundary.covers(common)
                ):
                    shape = trial
                    continue
            separate.append(other)
        parts = [*separate, shape]
    return [ring for g in parts for ring in rings(normalize(transform(g, lambda xy: xy / NM)))]


def public(board):
    """Return the v0.9.3 public spatial view with independent open-interior blocked polygons."""
    s = board.spec
    x0, y0, x1, y1 = s["window"]
    win = box(x0, y0, x1, y1)
    guard = box(x0 - GUARD_MM, y0 - GUARD_MM, x1 + GUARD_MM, y1 + GUARD_MM)
    gap = s["width_mm"] / 2 + 0.2

    raw_blocked = []
    for obs in obstacles(board):
        if obs.distance(win) > gap:
            continue
        expanded = obs.buffer(gap, quad_segs=3)
        if expanded.intersection(win).area <= 0:
            continue
        clipped = expanded.intersection(guard)
        raw_blocked.extend(rings(normalize(clipped)))

    path = path_for(board.root, s["signal"])
    start = [list(p) for p in path.coords]
    if start[0] != s["ends"][0]:
        start.reverse()

    return dict(
        brief=dict(
            ends=s["ends"],
            window=s["window"],
            width_mm=s["width_mm"],
            length_limit_mm=s["length_limit_mm"],
            gap_limit_mm=s["gap_limit_mm"],
            start=start,
            pads=rings(board.mask),
            blocked_rule=RULE,
        ),
        reference=rings(board.plane.intersection(win).simplify(0.025)),
        blocked=_pack(raw_blocked),
    )


def interior_length(line: LineString, blocked: list) -> float:
    """Measure deduplicated linear overlap of line with open interiors of serialized polygons."""
    return BlockedMap(blocked).interior_length(line)


def solve(view):
    """Search horizontal and vertical doglegs ranked by open-interior blocked crossing length."""
    b = view["brief"]
    a, z = b["ends"]
    index = BlockedMap(view["blocked"])
    plane = restore(view["reference"])
    excluded = restore(b["pads"])
    win = box(*b["window"])

    def ranked():
        for mid in candidates(a, z):
            pts = [a, *mid, z]
            if any(p == q for p, q in pairwise(pts)):
                continue
            line = LineString(pts)
            if not line.is_simple or line.length > b["length_limit_mm"] or not win.covers(line):
                continue
            missing = line.difference(excluded).difference(plane).length
            crossing = index.interior_length(line)
            yield (
                crossing > 0,
                crossing,
                missing > b["gap_limit_mm"],
                missing,
                line.length,
                bend_count(pts),
                mid,
            )

    best = min(ranked(), default=None)
    return best[-1] if best else b["start"][1:-1]
