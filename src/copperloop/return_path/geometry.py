"""Continuous arc-length measurements on filled copper, in mm."""

from itertools import pairwise

from shapely import LineString, Point, Polygon, get_parts, union_all
from shapely.ops import substring

from ..board import child, children
from ..real.edit import fill
from .fixtures import ANCHORS, LAYER, MARGIN, PLANE

EPS = 1e-6


def ground(root):
    """Union actual fill on exactly the selected net and physical layer."""
    return union_all(
        [
            fill(z, LAYER)
            for z in children(root, "zone")
            if children(z, "net") and child(z, "net")[1] == PLANE
        ]
    )


def reference(copper, anchors=ANCHORS):
    """A single ground pour component must reach both solid ground terminals."""
    hits = [p for p in get_parts(copper) if all(p.covers(Point(xy)) for xy in anchors)]
    return hits[0] if len(hits) == 1 else Polygon()


def coordinates(points):
    return [[round(float(v), 6) for v in p] for p in points]


def rings(copper):
    return [
        [coordinates(p.exterior.coords), *[coordinates(h.coords) for h in p.interiors]]
        for p in get_parts(copper)
        if p.geom_type == "Polygon" and not p.is_empty
    ]


def restore(polygons):
    return union_all([Polygon(shell, holes) for shell, *holes in polygons])


def gaps(path, region):
    """Split at real polygon boundaries. Merge adjacent spans even across bends."""
    spans = []
    cursor = 0.0
    for start, end in pairwise(path.coords):
        edge = LineString([start, end])
        intervals = []
        for part in get_parts(edge.difference(region)):
            if part.geom_type != "LineString" or part.is_empty:
                continue
            a, b = sorted(edge.project(Point(part.coords[i])) for i in (0, -1))
            intervals.append((cursor + a, cursor + b))
        for a, b in sorted(intervals):
            if spans and a <= spans[-1][1] + EPS:
                spans[-1] = (spans[-1][0], max(spans[-1][1], b))
            else:
                spans.append((a, b))
        cursor += edge.length
    return [(a, b) for a, b in spans if b - a > EPS]


def coverage(path, region):
    spans = gaps(path, region)
    missing = sum(b - a for a, b in spans)
    return dict(
        covered_pct=round(100 * max(0.0, 1 - missing / path.length), 6),
        missing_mm=round(missing, 6),
        longest_mm=round(max((b - a for a, b in spans), default=0), 6),
        gaps=[
            dict(
                start_mm=round(a, 6),
                end_mm=round(b, 6),
                length_mm=round(b - a, 6),
                points=coordinates(substring(path, a, b).coords),
            )
            for a, b in spans
        ],
    )


def evaluate(path, copper, margin=MARGIN):
    """Reject unsupported or edge-hugging traces without estimating current or impedance."""
    if path.is_empty or path.length <= EPS or not path.is_simple or path.is_ring or margin < 0:
        raise ValueError("Expected an open, simple trace and nonnegative margin")
    plane = reference(copper)
    safe = plane.buffer(-margin, quad_segs=64) if margin else plane
    return dict(
        length_mm=round(path.length, 6),
        common_reference=not plane.is_empty,
        isolated_mm=round(path.intersection(copper.difference(plane)).length, 6),
        edge_distance_mm=round(path.distance(plane.boundary), 6)
        if not plane.is_empty and plane.covers(path)
        else 0.0,
        projection=coverage(path, plane),
        corridor=coverage(path, safe),
    )
