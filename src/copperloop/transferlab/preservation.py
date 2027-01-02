"""Compare two freshly refilled, saved KiCad 10 boards as parsed S-expressions.

The caller authenticates the baseline, runs native checks and validates the
exact added cells separately. No path, zone cache or participant report input.
"""

import math
from collections import Counter, defaultdict
from hashlib import sha256

from sexpdata import Symbol, dumps
from shapely import Polygon, hausdorff_distance, make_valid, union_all
from shapely.errors import GEOSException

XOR_MM2 = 1e-8
BOUNDARY_MM = 1e-7
_ADDITIONS = frozenset({"footprint", "segment", "via"})


def _rows(obj, key):
    return [row for row in obj[1:] if type(row) is list and row and row[0] == Symbol(key)]


def _field(obj, key):
    rows = _rows(obj, key)
    if len(rows) != 1 or len(rows[0]) != 2 or type(rows[0][1]) is not str:
        raise ValueError("invalid_saved_field")
    return rows[0][1]


def _digest(node):
    return sha256(dumps(node).encode()).hexdigest()


def _inventory(board):
    if type(board) is not list or len(board) < 2 or board[0] != Symbol("kicad_pcb"):
        raise ValueError("expected_saved_board_tree")
    objects = Counter()
    for row in board[1:]:
        if type(row) is not list or not row or not isinstance(row[0], Symbol):
            raise ValueError("malformed_board_object")
        tag = str(row[0])
        if tag == "zone":
            # Only the direct output polygons are disposable, never the
            # clearance, priority, contour, keepout, fill mode or other fields.
            row = [
                v for v in row if not (type(v) is list and v and v[0] == Symbol("filled_polygon"))
            ]
        objects[tag, _digest(row)] += 1
    return objects


def _restricted(obj):
    """Do not smuggle new board edges or zones through an added footprint."""
    for row in obj[1:]:
        if type(row) is not list or not row:
            continue
        if str(row[0]) in {"zone", "rule_area", "keepout", "setup", "net_class"}:
            return True
        if str(row[0]) in {"layer", "layers"} and "Edge.Cuts" in row[1:]:
            return True
        if _restricted(row):
            return True
    return False


def _permitted(old, new, extra):
    if any(tag not in _ADDITIONS or n != 1 or (tag, key) in old for (tag, key), n in extra.items()):
        return False
    seen = set()
    for row in new[1:]:
        for item in _rows(row, "uuid"):
            token = dumps(item)
            if token in seen:
                return False
            seen.add(token)
        tag = str(row[0])
        if tag in _ADDITIONS and (tag, _digest(row)) in extra and _restricted(row):
            return False
    return True


def _regions(shape):
    if shape.is_empty:
        return
    if shape.geom_type == "Polygon":
        yield shape
    elif shape.geom_type in {"MultiPolygon", "GeometryCollection"}:
        for child in shape.geoms:
            yield from _regions(child)


def _polygon(fill):
    pts = _rows(fill, "pts")
    if len(pts) != 1:
        raise ValueError("missing_fill_points")
    coords = []
    for p in pts[0][1:]:
        if (
            type(p) is not list
            or len(p) != 3
            or p[0] != Symbol("xy")
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in p[1:])
        ):
            raise ValueError("invalid_fill_point")
        coords.append(tuple(p[1:]))
    if len(coords) < 3:
        raise ValueError("degenerate_fill")
    poly = Polygon(coords)
    if poly.is_valid:
        return poly
    # KiCad fractures holes into a single walked outline with a doubled
    # bridge. GEOS linework restores the rings independent of winding. Keep
    # the polygons, not the zero-area bridge line in the GeometryCollection.
    path = coords[:-1] if coords[-1] == coords[0] else coords
    if len(path) == len(set(path)):
        raise ValueError("crossing_fill")
    pieces = list(_regions(make_valid(poly)))
    if not pieces or any(p.is_empty or p.area <= 0 for p in pieces):
        raise ValueError("degenerate_fill")
    return union_all(pieces)


def _fills(board):
    groups = defaultdict(list)
    for zone in _rows(board, "zone"):
        for fill in _rows(zone, "filled_polygon"):
            net = _field(zone, "net")
            layer = _field(fill, "layer")
            if not net or _rows(zone, "keepout") or layer not in ("F.Cu", "B.Cu"):
                raise ValueError("unexpected_fill")
            if net != "GND":
                groups[net, layer].append(_polygon(fill))
    result = {}
    for key, parts in groups.items():
        shape = union_all(parts)
        if shape.is_empty or not shape.is_valid or not math.isfinite(shape.area) or shape.area <= 0:
            raise ValueError("invalid_copper")
        result[key] = shape
    return result


def _topology(geom):
    holes = sorted(len(p.interiors) for p in _regions(geom))
    return dict(components=len(holes), holes=sum(holes), holes_per_component=holes)


def _difference(key, before, after):
    old = _topology(before)
    new = _topology(after)
    missing = before.is_empty or after.is_empty
    distance = None
    if not missing:
        distance = (
            0.0
            if before.equals(after)
            else float(hausdorff_distance(before.boundary, after.boundary, densify=0.25))
        )
    xor = before.symmetric_difference(after).area
    removed = before.difference(after).area
    added = after.difference(before).area
    if any(not math.isfinite(x) for x in (distance, xor, removed, added) if x is not None):
        raise ValueError("invalid_copper_metric")
    return dict(
        net=key[0],
        layer=key[1],
        old=old,
        new=new,
        old_mm2=before.area,
        new_mm2=after.area,
        removed_mm2=removed,
        added_mm2=added,
        xor_mm2=xor,
        hausdorff_mm=distance,
        topology_ok=old == new,
        area_ok=xor <= XOR_MM2,
        boundary_ok=distance is not None and distance <= BOUNDARY_MM,
    )


def _counts(items):
    counts = Counter()
    for (tag, _), n in items.items():
        counts[tag] += n
    return dict(sorted(counts.items()))


def compare(old, new) -> dict:
    """Check preservation only. A no-op preserves the board but adds no cell."""
    original = _inventory(old)
    candidate = _inventory(new)
    removed = original - candidate
    added = candidate - original
    lost = _counts(removed)
    extra = _counts(added)
    try:
        before, after = _fills(old), _fills(new)
        copper = [
            _difference(key, before.get(key, Polygon()), after.get(key, Polygon()))
            for key in sorted(before.keys() | after.keys())
        ]
    except GEOSException as exc:
        raise ValueError("unmeasurable_saved_copper") from exc
    checks = dict(
        original_objects=not removed,
        allowed_additions=_permitted(original, new, added),
        zone_definitions="zone" not in lost and "zone" not in extra,
        non_ground_keys=before.keys() == after.keys(),
        non_ground_topology=all(v["topology_ok"] for v in copper),
        non_ground_area=all(v["area_ok"] for v in copper),
        non_ground_boundary=all(v["boundary_ok"] for v in copper),
    )
    return dict(
        passed=all(checks.values()),
        checks=checks,
        limits=dict(xor_mm2=XOR_MM2, hausdorff_mm=BOUNDARY_MM),
        original=_counts(original),
        candidate=_counts(candidate),
        removed=lost,
        added=extra,
        copper=copper,
    )
