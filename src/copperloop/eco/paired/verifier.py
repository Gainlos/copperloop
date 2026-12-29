"""Grade the KiCad artifact against the pinned source, without solver history."""

from math import isclose

from shapely import LineString, union_all

from ...board import child, children, read_board, refill
from ...placement.board import current, move
from ...planning.geometry import Layout, net
from ...real.dataset import error_counts
from ...real.sources import copy_rules
from ...routing.grade import evaluate, protected
from ..verifier import locality
from .engine import check_placement, frozen, scene_for, stripped
from .orders import GRID


def chain(edges, pins):
    """A single open chain between pad/launch centers. No loops or length padding."""
    neighbors = {}
    for a, b in edges:
        for p, q in ((a, b), (b, a)):
            neighbors.setdefault(tuple(p), []).append(tuple(q))
    a, b = map(tuple, pins)
    if any(len(v) != (1 if k in (a, b) else 2) for k, v in neighbors.items()):
        return False
    path = [a]
    for _ in edges:
        nxt = [p for p in neighbors.get(path[-1], []) if p not in path]
        if len(nxt) != 1:
            return False
        path.append(nxt[0])
    return len(path) > 1 and path[-1] == b and LineString(path).is_simple


def copper(root, signal):
    lines = {}
    for t in children(root, "segment"):
        if net(t) == signal:
            a, b = (child(t, k)[1:] for k in ("start", "end"))
            lines.setdefault(child(t, "layer")[1], []).append(LineString([a, b]))
    return {layer: union_all(v) for layer, v in lines.items()}


def measurements(source, root, order):
    layout = Layout(root)
    routes = []
    for c in order.routes:
        scene = scene_for(root, order, c, layout)
        tracks = [
            [child(t, "layer")[1], child(t, "start")[1:], child(t, "end")[1:], child(t, "width")[1]]
            for t in children(root, "segment")
            if net(t) == c.signal and not frozen(order, t)
        ]
        _, _, connected, spec, clear = evaluate(scene, dict(tracks=tracks, vias=[]))
        edges = [[a, b] for _, a, b, _ in tracks]
        old, new = copper(source, c.signal), copper(root, c.signal)
        retained = sum(line.intersection(old[k]).length for k, line in new.items() if k in old)
        routes.append(
            dict(
                net=c.signal,
                segments=edges,
                connected=connected,
                spec=spec,
                clear=clear,
                chain=chain(edges, scene.pins.values()),
                length_mm=round(sum(g.length for g in new.values()), 6),
                original_mm=round(sum(g.length for g in old.values()), 6),
                retained_mm=round(retained, 6),
            )
        )
    return routes


def integrity(source, order, root):
    """Only the approved translations and editable straight tracks may differ."""
    actual = current(root, order.placement)
    expected = move(source, order.placement, actual)
    return protected(stripped(expected, order), ()) == protected(stripped(root, order), ())


def pose_ok(original, actual):
    if original.ref != actual.ref or original.angle != actual.angle:
        return False
    steps = [(actual.x - original.x) / GRID, (actual.y - original.y) / GRID]
    return any(round(v) for v in steps) and all(
        abs(round(v)) <= 8 and isclose(v, round(v), abs_tol=1e-7) for v in steps
    )


def grade(order, before, submitted, folder):
    source = read_board(before)
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "after.kicad_pcb"
    with path.open("xb") as stream:
        stream.write(submitted.read_bytes())
    copy_rules(before, path)
    raw = read_board(path)
    drc = refill(path)
    root = read_board(path)
    errors, opens = error_counts(drc)
    dangling = sum(
        v["type"] in ("track_dangling", "via_dangling") and not v.get("excluded", False)
        for v in drc["violations"]
    )
    changed = locality(source, root, order.window)
    initial = order.placement.initial()
    actual = current(root, order.placement)
    routes = measurements(source, root, order)
    lengths = [round(sum(t["length_mm"] for t in routes[j : j + 2]), 6) for j in (0, 2)]
    skew = round(abs(lengths[0] - lengths[1]), 6)
    checks = dict(
        drc=errors == 0,
        connected=opens == 0,
        no_dangling=dangling == 0,
        preserved=all(integrity(source, order, b) for b in (raw, root)),
        movement=all(
            pose_ok(a, b) for a, b in zip(initial.placements, actual.placements, strict=True)
        ),
        placement=not check_placement(root, order, Layout(root)),
        geometry=all(t["spec"] and t["clear"] for t in routes),
        topology=all(t["connected"] and t["chain"] for t in routes),
        length=max(lengths) <= order.length,
        skew=skew <= order.skew,
        locality=changed is not None and changed[1] <= order.outside,
    )
    passed = all(checks.values())
    reuse = sum(t["retained_mm"] for t in routes) / sum(t["original_mm"] for t in routes)
    score = round(80 + 10 * min(1, reuse) + 10 * (1 - skew / order.skew), 3) if passed else 0
    return dict(
        passed=passed,
        score=score,
        checks=checks,
        errors=errors,
        opens=opens,
        dangling=dangling,
        positions=actual.model_dump(mode="json"),
        routes=routes,
        lengths_mm=lengths,
        skew_mm=skew,
        outside_mm2=round(changed[1], 9) if changed else None,
    )
