"""Score a submitted PCB using a pinned source and fresh KiCad measurements."""

from collections import Counter
from pathlib import Path

from sexpdata import dumps
from shapely import LineString, box, union_all

from ..board import child, children, read_board, refill
from ..placement.board import current, move, placement_checks
from ..planning.geometry import net
from ..real.dataset import error_counts
from ..real.edit import fill, layers, planes
from ..real.sources import copy_rules
from ..routing.board import Scene
from ..routing.grade import evaluate, geometry, protected


def locality(source, result, window):
    """Sum symmetric differences by zone identity and physical layer, never net area."""
    old, new = planes(source), planes(result)
    if old.keys() != new.keys():
        return None
    region = box(*window)
    inside = outside = 0.0
    for uid, z in old.items():
        for layer in layers(z):
            change = fill(z, layer).symmetric_difference(fill(new[uid], layer))
            inside += change.intersection(region).area
            outside += change.difference(region).area
    return inside, outside


def locked(root, order):
    return Counter(
        dumps(t)
        for t in children(root, "segment")
        if (order.frozen_net and net(t) == order.frozen_net)
        or (order.locked_segment and child(t, "uuid")[1] == order.locked_segment)
    )


def conflict(source, order):
    """Would the frozen copper still connect both pads after the requested move?"""
    if not order.frozen_net:
        return False
    c = next(c for c in order.routes if c.signal == order.frozen_net)
    shifted = move(source, order.placement, order.plan)
    return not evaluate(Scene(shifted, c), geometry(source, c))[2]


def fixed(source, candidate, order):
    # Exempt just the approved translation and two sets of straight tracks.
    actual = current(candidate, order.placement)
    expected = move(source, order.placement, actual)
    return (
        actual.placements[0].angle == order.start.angle
        and protected(expected, order.routes) == protected(candidate, order.routes)
        and Counter(map(dumps, children(source, "via")))
        == Counter(map(dumps, children(candidate, "via")))
    )


def centerlines(segments):
    return union_all([LineString([a, b]) for a, b in segments])


def lengths(original, submitted):
    old, new = centerlines(original), centerlines(submitted)
    return dict(
        original_mm=round(old.length, 6),
        length_mm=round(new.length, 6),
        retained_mm=round(new.intersection(old).length, 6),
    )


def tracks(source, root, order):
    evidence = {}
    for c in order.routes:
        copper = geometry(root, c)
        _, _, connected, spec, clear = evaluate(Scene(root, c), copper)

        original = [[a, b] for _, a, b, _ in geometry(source, c)["tracks"]]
        submitted = [[a, b] for _, a, b, _ in copper["tracks"]]
        evidence[c.signal] = dict(
            connected=connected,
            spec=spec,
            clear=clear,
            segments=submitted,
            **lengths(original, submitted),
        )
    return evidence


def quality(routes):
    """Credit centerline reuse on the same net even when segments are split."""
    old = sum(v["original_mm"] for v in routes.values())
    new = sum(v["length_mm"] for v in routes.values())
    common = sum(v["retained_mm"] for v in routes.values())
    return round(80 + 10 * min(1, common / old) + 10 * min(1, old / new), 3)


def grade(order, before: Path, submitted: Path, folder: Path, review=None):
    """Read the submitted board only. Never use its project, reports or solver trace."""
    source = read_board(before)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "after.kicad_pcb"
    with path.open("xb") as stream:
        stream.write(submitted.read_bytes())
    copy_rules(before, path)
    raw = read_board(path)
    drc = refill(path)
    result = read_board(path)
    errors, opens = error_counts(drc)
    warnings = Counter(
        v["type"] for v in drc["violations"] if v["severity"] == "warning" and not v.get("excluded")
    )
    checks = dict(drc=errors == 0, connected=opens == 0)
    changed = locality(source, result, order.window)
    actual = current(result, order.placement)
    routes = {}
    if review is not None:
        checks.update(
            conflict=conflict(source, order),
            named_net=review == order.frozen_net,
            unchanged=raw == source
            and protected(source, ()) == protected(result, ())
            and changed is not None
            and sum(changed) <= 1e-6,
        )
    else:
        issues = placement_checks(result, order.placement)
        routes = tracks(source, result, order)
        checks.update(
            target=actual == order.plan,
            placement=not any(issues.values()),
            preserved=all(fixed(source, b, order) for b in (raw, result)),
            locks=all(locked(source, order) == locked(b, order) for b in (raw, result)),
            route_geometry=all(r["spec"] and r["clear"] for r in routes.values()),
            route_connectivity=all(r["connected"] for r in routes.values()),
            no_dangling=not warnings["track_dangling"],
            locality=changed is not None and changed[1] <= order.outside_limit,
        )
    passed = all(checks.values())
    score = 0
    if passed:
        score = 100 if review is not None else quality(routes)
    return dict(
        case=order.id,
        board=order.board,
        review=review,
        pose=actual.placements[0].model_dump(),
        errors=errors,
        unconnected=opens,
        warnings=dict(warnings),
        routes=routes,
        inside_mm2=round(changed[0], 9) if changed else None,
        outside_mm2=round(changed[1], 9) if changed else None,
        checks=checks,
        passed=passed,
        score=score,
    )
