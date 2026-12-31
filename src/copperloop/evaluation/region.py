"""Spatial queries over the public map. The query edge is never a new legal seam."""

from copy import deepcopy
from itertools import combinations
from math import isfinite

from shapely import box, get_parts, normalize, transform, union_all

from ..return_path.geometry import rings
from .open_map import GUARD_MM, NM, _polygon

MIN_SPAN_MM = 0.05
DEFAULT_MARGIN_MM = 0.6


def _bounds(raw):
    if (
        not isinstance(raw, list)
        or len(raw) != 4
        or any(type(v) not in (int, float) or abs(v) > 1e4 or not isfinite(v) for v in raw)
    ):
        raise ValueError("Expected four finite XY bounds in mm")
    coords = [round(round(v, 6) * NM) for v in raw]
    x, y, u, v = coords
    if min(u - x, v - y) < round(MIN_SPAN_MM * NM):
        raise ValueError("Window must span at least 0.05 mm on both axes")
    return coords


def _clip(item, roi, check, guard, reference):
    """Clip each source polygon independently. Never union distinct obstacles."""
    poly = _polygon(item)
    hit = poly.intersection(roi)
    if hit.area <= 0 and not (reference and hit.length > 0):
        return []
    if guard.covers(poly):
        return [item]
    parts = [
        piece
        for piece in get_parts(poly.intersection(guard))
        if piece.geom_type == "Polygon" and piece.intersects(check)
    ]
    clipped = [ring for p in parts for ring in rings(normalize(transform(p, lambda xy: xy / NM)))]
    try:
        rounded = [_polygon(r) for r in clipped]
    except ValueError:
        return [item]
    # The extra nanometre also checks the actual ROI boundary. Reject rounding
    # changes along oblique edges and new contacts between originally split parts.
    if any(a.intersects(b) for a, b in combinations(rounded, 2)):
        return [item]
    if not poly.intersection(check).equals(union_all(rounded).intersection(check)):
        return [item]
    return clipped


def default_window(brief):
    """Endpoint box with a fixed 0.6 mm halo for deterministic policies."""
    x, y, u, v = brief["window"]
    xs, ys = zip(*brief["ends"], strict=True)
    margin = DEFAULT_MARGIN_MM
    return [
        round(n, 6)
        for n in (
            max(x, min(xs) - margin),
            max(y, min(ys) - margin),
            min(u, max(xs) + margin),
            min(v, max(ys) + margin),
        )
    ]


def select(view, bounds):
    """Return both maps, accurate within bounds. A full query reproduces the input maps."""
    window = _bounds(view["brief"]["window"])
    coords = _bounds(bounds)
    x, y, u, v = coords
    if x < window[0] or y < window[1] or u > window[2] or v > window[3]:
        raise ValueError("Bounds must lie inside the work window")
    if coords == window:
        return deepcopy(
            dict(
                window=view["brief"]["window"], reference=view["reference"], blocked=view["blocked"]
            )
        )
    roi = box(*coords)
    check = box(x - 1, y - 1, u + 1, v + 1)
    g = round(GUARD_MM * NM)
    guard = box(x - g, y - g, u + g, v + g)
    result = {"window": [n / NM for n in coords]}
    for key in ("reference", "blocked"):
        result[key] = [
            ring
            for item in view[key]
            for ring in _clip(item, roi, check, guard, key == "reference")
        ]
    return deepcopy(result)
