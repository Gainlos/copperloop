"""Reconstruct each result from saved copper, including the reference control."""

from collections import Counter, defaultdict
from itertools import combinations
from math import comb

from shapely import LineString, Point, box, union_all

from ..board import child, read_board, refill
from ..planning.geometry import EDGE_MARGIN, SIDES
from ..real.dataset import error_counts
from ..real.grading import signature
from .board import DRILL, GAP, VIA, Scene, editable


def fixed(root, case):
    return protected(root, (case,))


def protected(root, cases):
    return Counter(
        signature(o, ("filled_polygon",) if str(o[0]) == "zone" else ())
        for o in root[1:]
        if not any(editable(o, case) for case in cases)
    )


def geometry(root, case):
    tracks = []
    vias = []
    for obj in root[1:]:
        if not editable(obj, case):
            continue
        if str(obj[0]) == "segment":
            tracks.append(
                [
                    child(obj, "layer")[1],
                    child(obj, "start")[1:],
                    child(obj, "end")[1:],
                    child(obj, "width")[1],
                ]
            )
        else:
            vias.append(
                [
                    child(obj, "at")[1:3],
                    child(obj, "size")[1],
                    child(obj, "drill")[1],
                    child(obj, "layers")[1:],
                ]
            )
    return dict(tracks=tracks, vias=vias)


def metrics(copper):
    length = 0
    ends = defaultdict(list)
    for side, a, b, _ in copper["tracks"]:
        length += LineString([a, b]).length
        for p, q in ((a, b), (b, a)):
            ends[side, *p].append((q[0] - p[0], q[1] - p[1]))
    # Do not reward merging collinear pieces or count T junctions as corners.
    bends = 0
    for directions in ends.values():
        if len(directions) == 2:
            (x, y), (u, v) = directions
            bends += int(abs(x * v - y * u) > 1e-10 or x * u + y * v >= 0)
    return dict(length_mm=round(length, 6), via_count=len(copper["vias"]), bends=bends)


def connectivity(pieces, n):
    """Pin-pair connectivity on each face. A through via is one node on both faces."""
    labels = list(range(len(pieces)))
    for i, j in combinations(range(len(pieces)), 2):
        sides, a = pieces[i]
        other, b = pieces[j]
        if labels[i] != labels[j] and sides & other and a.intersects(b):
            old = labels[j]
            labels = [labels[i] if k == old else k for k in labels]
    joined = sum(comb(count, 2) for count in Counter(labels[:n]).values())
    return joined, comb(n, 2), len(set(labels)) == 1


def evaluate(scene, copper):
    case = scene.case
    pieces = [({"F.Cu"}, g) for g in scene.pads.values()]
    spec = bool(copper["tracks"])
    window = box(*case.window)
    clearance = True
    for side, a, b, width in copper["tracks"]:
        line = LineString([a, b])
        spec &= (
            side in case.sides and width == case.width and line.length > 0 and window.covers(line)
        )
        pieces.append(({side}, line.buffer(width / 2)))
    for xy, size, drill, layers in copper["vias"]:
        spec &= (
            len(case.sides) == 2
            and layers == list(SIDES)
            and size == VIA
            and drill == DRILL
            and window.covers(Point(*xy))
        )
        pieces.append((set(layers), Point(*xy).buffer(size / 2)))
    for idx, side in enumerate(case.sides):
        routed = union_all([g for sides, g in pieces[len(scene.pins) :] if side in sides])
        if routed.is_empty:
            continue
        if (
            not scene.outline.covers(routed)
            or scene.outline.boundary.distance(routed) < EDGE_MARGIN
        ):
            spec = False
        if idx == 0 and case.barrier and routed.intersects(box(*case.barrier)):
            spec = False
        if any(routed.distance(g) < GAP - 1e-6 for _, g in scene.obstacles[idx]):
            clearance = False
    if case.barrier and len(copper["vias"]) < 2:
        spec = False
    joined, total, whole = connectivity(pieces, len(scene.pins))
    return joined, total, whole, spec, clearance


def score(checks, ratio, actual, reference):
    complete = checks["connected"] and checks["task_constraints"]
    parts = dict(
        connectivity=40 * ratio,
        design_rules=20 * int(checks["design_rules"]),
        preservation=10 * int(checks["preserved"]),
    )
    for name, weight, offset in (("length_mm", 15, 0), ("via_count", 10, 1), ("bends", 5, 1)):
        parts[name] = (
            weight * min(1, (reference[name] + offset) / (actual[name] + offset))
            if complete and actual["length_mm"]
            else 0
        )
    parts = {key: round(val, 3) for key, val in parts.items()}
    raw = round(sum(parts.values()), 3)
    passed = all(checks.values())
    return dict(passed=passed, points=parts, diagnostic=raw, score=raw if passed else 0)


class Verifier:
    """Host only. Never send the reference board or its coordinates to a planner."""

    def __init__(self, source, reference, case):
        root = read_board(source)
        self.case = case
        self.scene = Scene(root, case)
        self.frozen = fixed(root, case)
        self.reference = metrics(geometry(read_board(reference), case))

    def measure(self, path):
        drc = refill(path)
        return self.grade(read_board(path), drc)

    def grade(self, root, drc):
        copper = geometry(root, self.case)
        actual = metrics(copper)
        joined, total, whole, spec, clearance = evaluate(self.scene, copper)
        errors, missing = error_counts(drc)
        violations = [v for v in drc["violations"] if not v.get("excluded")]
        critical = [
            v
            for v in violations
            if v["severity"] == "error"
            or v["type"] in ("track_dangling", "via_dangling", "tracks_crossing", "shorting_items")
        ]
        checks = dict(
            connected=whole and missing == 0,
            design_rules=not critical and clearance,
            preserved=fixed(root, self.case) == self.frozen,
            task_constraints=spec,
        )
        return dict(
            **score(checks, joined / total, actual, self.reference),
            checks=checks,
            errors=errors,
            unconnected=missing,
            warnings=sum(v["severity"] == "warning" for v in violations),
            pin_pairs=[joined, total],
            clearance=clearance,
            metrics=actual,
            issues=[
                dict(type=v["type"], at=[p["pos"] for p in v.get("items", []) if "pos" in p])
                for v in sorted(
                    critical,
                    key=lambda v: (v["type"], str([i.get("pos") for i in v.get("items", [])])),
                )[:5]
            ],
            copper=copper,
        )
