"""Independent, artifact-based checks for existing-plane and local-pour edits."""

from collections import Counter
from copy import deepcopy
from pathlib import Path

from sexpdata import dumps
from shapely import Point, box, get_parts

from ..board import child, children, polygon, read_board, refill
from ..planning.geometry import Layout
from ..planning.objective import OpenTask
from .dataset import EditTask, error_counts
from .edit import Edit, clearance, fill, layers, planes, select

AREA_EPS = 0.001  # square mm
LABELS = {
    "board_preserved": "Routing, components, board outline and settings preserved",
    "zones_preserved": "Expected zone count, other zones and teardrops preserved",
    "requested_edit": "Correct net, layer, clearance and boundary",
    "locality": "Copper change confined to the requested scope",
    "anchor_connected": "New fill reaches the specified ground via",
    "connected_area": "Minimum area in one piece at the target via",
    "via_gap": "Fill respects the required gap to the protected via",
    "drc_clean": "No DRC errors or unconnected items",
    "minimum_coverage": "Measured target reached on every required layer",
}


def signature(zone, skip=()):
    return dumps([p for p in zone if not isinstance(p, list) or str(p[0]) not in skip])


def board_signature(root):
    return Counter(dumps(x) for x in root[1:] if str(x[0]) != "zone")


def teardrops(root):
    # KiCad reassigns generated teardrop priority numbers on each save.
    return Counter(
        signature(z, ("priority",))
        for z in children(root, "zone")
        if children(z, "attr") and children(child(z, "attr"), "teardrop")
    )


def intact(original, current, except_id, window, plan):
    if not original.keys() <= current.keys():
        return False
    for zid, z in original.items():
        if zid == except_id:
            continue
        other = current[zid]
        if signature(z, ("filled_polygon",)) != signature(other, ("filled_polygon",)):
            return False
        for layer in layers(z):
            changed = fill(z, layer).symmetric_difference(fill(other, layer))
            if window is not None and layer == plan.layer and child(z, "net")[1] == plan.net:
                # KiCad may trim the edge of the neighboring fill when abutting
                # a new patch. Check its definition exactly and allow only a seam.
                changed = changed.difference(window.buffer(0.25))
            if changed.area > AREA_EPS:
                return False
    return True


def anchor_ok(root, plan, anchor, copper):
    return copper.covers(Point(*anchor)) and any(
        tuple(child(v, "at")[1:]) == anchor
        and child(v, "net")[1] == plan.net
        and child(v, "layers")[1:] == ["F.Cu", "B.Cu"]
        for v in children(root, "via")
    )


def via_gap(root, zone, guard):
    matches = [
        v
        for v in children(root, "via")
        if tuple(child(v, "at")[1:]) == guard.at
        and child(v, "net")[1] == guard.net
        and child(v, "layers")[1:] == ["F.Cu", "B.Cu"]
    ]
    if len(matches) != 1:
        raise ValueError("Expected one named through via for the clearance check")
    if zone is None:
        return None
    radius = child(matches[0], "size")[1] / 2
    distances = []
    for side in layers(zone):
        copper = fill(zone, side)
        if copper.is_empty:
            return None
        distances.append(max(0, copper.distance(Point(*guard.at)) - radius))
    return min(distances)


def grade_edit(before: Path, after: Path, plan: Edit, task: EditTask | OpenTask, drc: dict) -> dict:
    """Read saved polygons only. Never accept the planner's fill estimate."""
    base = read_board(before)
    spatial = isinstance(task, OpenTask)
    if spatial:
        anchor, guard = task.validate_preview(plan, [], Layout(base))
    else:
        if plan not in task.plans:
            raise ValueError("Edit outside task constraints")
        anchor, guard = task.anchor, task.guard
    candidate = read_board(after)
    original = planes(base)
    current = planes(candidate)
    added = current.keys() - original.keys()
    window = box(*plan.region) if plan.region else None
    local = plan.action == "local"
    source = None if local else select(base, plan)
    zid = None if local else child(source, "uuid")[1]
    errors, unconnected = error_counts(drc)
    checks = {
        "board_preserved": board_signature(base) == board_signature(candidate),
        "zones_preserved": len(added) == int(local)
        and teardrops(base) == teardrops(candidate)
        and intact(original, current, zid, window if local else None, plan)
        and all(
            child(p, "layer")[1] in layers(z)
            for z in current.values()
            for p in children(z, "filled_polygon")
        ),
        "requested_edit": False,
        "locality": False,
        "drc_clean": not errors and not unconnected,
    }
    connected = 0.0
    zone = None
    measurements = {}
    outside = 0.0
    if local:
        checks["anchor_connected"] = False
        if len(added) == 1:
            zone = current[next(iter(added))]
            area = fill(zone, plan.layer)
            outside = area.difference(window).area
            checks["requested_edit"] = (
                child(zone, "net")[1] == plan.net
                and layers(zone) == [plan.layer]
                and clearance(zone) == plan.clearance_mm
                and child(zone, "priority")[1] == 1
                and child(zone, "min_thickness")[1] == 0.25
                and child(child(zone, "fill"), "island_removal_mode")[1] == 0
                and len(children(zone, "polygon")) == 1
                and polygon(child(zone, "polygon")).symmetric_difference(window).area <= AREA_EPS
            )
            checks["locality"] = outside <= AREA_EPS and not area.is_empty
            checks["anchor_connected"] = anchor_ok(base, plan, anchor, area)
            if spatial:
                connected = max(
                    (
                        p.area
                        for p in get_parts(area.intersection(window))
                        if p.covers(Point(*anchor))
                    ),
                    default=0.0,
                )
                measurements[plan.layer] = 100 * connected / window.area
            else:
                measurements[plan.layer] = 100 * area.intersection(window).area / window.area
    elif zid in current:
        zone = current[zid]
        expected = deepcopy(source)
        if plan.action == "clearance":
            child(child(expected, "connect_pads"), "clearance")[1] = plan.clearance_mm
            checks["requested_edit"] = clearance(source) != plan.clearance_mm and signature(
                expected, ("filled_polygon",)
            ) == signature(zone, ("filled_polygon",))
            outline = polygon(child(source, "polygon"))
            changed = 0.0
            for layer in layers(source):
                area = fill(zone, layer)
                changed += area.symmetric_difference(fill(source, layer)).area
                outside += area.difference(outline).area
                measurements[layer] = 100 * area.intersection(outline).area / outline.area
            checks["locality"] = changed > AREA_EPS and outside <= AREA_EPS
        else:
            contours = children(zone, "polygon")
            ignored = ("polygon", "filled_polygon")
            checks["requested_edit"] = (
                signature(expected, ignored) == signature(zone, ignored)
                and clearance(zone) == plan.clearance_mm
                and len(contours) == 2
                and polygon(contours[0]).equals(polygon(child(source, "polygon")))
                and polygon(contours[1]).symmetric_difference(window).area <= AREA_EPS
            )
            for layer in layers(source):
                old, new = fill(source, layer), fill(zone, layer)
                occupied = old.intersection(window).area
                residual = new.intersection(window).area
                measurements[layer] = 100.0 if occupied > AREA_EPS and residual <= AREA_EPS else 0.0
                # Minimum-width cleanup can round corners just outside a cut.
                seam = child(zone, "min_thickness")[1] / 2
                outside += old.symmetric_difference(new).difference(window.buffer(seam)).area
            checks["locality"] = outside <= AREA_EPS
    extra = {}
    if spatial:
        checks["connected_area"] = connected >= task.min_area_mm2
        extra.update(
            connected_mm2=round(connected, 5), window_mm2=round(window.area, 5), anchor_mm=anchor
        )
    if guard:
        gap = via_gap(base, zone, guard)
        checks["via_gap"] = gap is not None and gap >= guard.gap_mm
        extra["via_gap_mm"] = round(gap, 5) if gap is not None else None
    coverage = min(measurements.values(), default=0)
    checks["minimum_coverage"] = coverage >= task.min_coverage
    passed = all(checks.values())
    valid = all(v for k, v in checks.items() if k not in ("minimum_coverage", "connected_area"))
    progress = min(1, coverage / task.min_coverage)
    if spatial:
        progress = min(progress, connected / task.min_area_mm2)
    points = {
        "progress": round(task.rubric.progress * progress, 2) if valid else 0,
        "threshold": task.rubric.threshold if passed else 0,
    }
    return {
        "passed": passed,
        "checks": checks,
        "coverage_pct": round(coverage, 2),
        **extra,
        "per_layer_pct": {side: round(n, 2) for side, n in measurements.items()},
        "outside_mm2": round(outside, 6),
        "score": sum(points.values()),
        "points": points,
        "errors": errors,
        "warnings": sum(v["severity"] == "warning" for v in drc["violations"]),
        "unconnected": unconnected,
    }


def measure_edit(board: Path, source: Path, plan: Edit, task: EditTask | OpenTask):
    if isinstance(task, OpenTask):
        task.validate_preview(plan, [], Layout(read_board(source)))
    elif plan not in task.plans:
        raise ValueError("Edit outside task constraints")
    return grade_edit(source, board, plan, task, refill(board))
