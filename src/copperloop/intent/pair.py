"""Geometric pair metrics and two bounded operations for the pinned board family."""

from math import dist, sqrt

from shapely import LineString, box, union_all

from ..competition.engine import occupied
from ..routing.board import GAP, Route
from ..routing.search import NoPath
from .dataset import USB


def parallel_length(tracks, peer):
    """Sum the union of qualifying projected spans on each source segment."""
    total = 0.0
    for layer, a, b, width in tracks:
        length = dist(a, b)
        if not length:
            continue
        x, y = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        spans = []
        for side, c, d, w in peer:
            if side != layer or abs(x * (d[1] - c[1]) - y * (d[0] - c[0])) > 1e-6:
                continue
            gap = abs(x * (c[1] - a[1]) - y * (c[0] - a[0])) - (width + w) / 2
            if not GAP - 1e-6 <= gap <= 0.30 + 1e-6:
                continue
            lo, hi = sorted(x * (p[0] - a[0]) + y * (p[1] - a[1]) for p in (c, d))
            spans.append((max(0, lo), min(length, hi)))
        end = 0.0
        for lo, hi in sorted(spans):
            total += max(0, hi - max(end, lo))
            end = max(hi, end)
    return total


def measure_pair(nets):
    if any(n not in nets or not nets[n]["connected"] for n in USB):
        return None
    lengths = [nets[n]["metrics"]["length_mm"] for n in USB]
    if min(lengths) <= 0:
        return None
    segments = [nets[n]["copper"]["tracks"] for n in USB]
    fractions = [
        min(1.0, parallel_length(segments[i], segments[1 - i]) / lengths[i]) for i in range(2)
    ]
    return dict(
        skew_mm=round(abs(lengths[0] - lengths[1]), 6),
        parallel=[round(f, 6) for f in fractions],
        minimum=round(min(fractions), 6),
    )


def available(scene, route, taken):
    copper = occupied(route, scene.case.width)
    if not box(*scene.case.window).covers(copper):
        return False
    return all(copper.distance(g) >= GAP - 1e-6 for _, g in scene.obstacles[0]) and all(
        copper.distance(g) >= GAP - 1e-6 for g in taken.values()
    )


def coupled(scenes, taken):
    """Search a shared 45-degree corridor with symmetric fanout from actual pad centers."""
    (a, b), (c, d) = [sorted(scenes[n].pins.values()) for n in USB]
    if a[0] != c[0] or b[0] != d[0] or a[1] >= c[1] or b[1] >= d[1]:
        raise NoPath("Expected aligned pad columns")
    start, end = (a[1] + c[1]) / 2, (b[1] + d[1]) / 2
    half = (c[1] - a[1]) / 2
    fan = (d[1] - b[1]) / 2 - half
    run = start - end
    if run <= 0 or fan <= 0:
        raise NoPath("Unsupported fanout orientation")
    # Offset the two diagonal corners along x to maintain spacing through the turn.
    offset = (sqrt(2) - 1) * half
    for extension in (0.8, 1.0, 1.2):
        split = b[0] - extension - fan
        turn = (a[0] + split - run) / 2
        for delta in [0, *[s * i * 0.1 for i in range(1, 60) for s in (-1, 1)]]:
            paths = {}
            for name, p, q, sign in ((USB[0], a, b, -1), (USB[1], c, d, 1)):
                corner = turn + delta + sign * offset
                if corner < p[0] + 1 or corner + run > split - 0.25:
                    break
                y = end + sign * half
                pts = [
                    p,
                    (corner, p[1]),
                    (corner + run, y),
                    (split, y),
                    (q[0] - extension, q[1]),
                    q,
                ]
                route = Route(paths=[[(round(x, 6), round(t, 6), 0) for x, t in pts]])
                if not available(scenes[name], route, taken):
                    break
                paths[name] = route
            if len(paths) == 2:
                left, right = [occupied(paths[n], scenes[n].case.width) for n in USB]
                if left.distance(right) >= GAP - 1e-6:
                    return paths
    raise NoPath("No clear paired corridor")


def tune(scene, route, delta, taken):
    """Add a symmetric 45° jog on an existing straight run of the shorter conductor."""
    depth = delta / (2 * (sqrt(2) - 1))
    if depth < 0.05 or len(route.paths) != 1:
        raise NoPath("A single path with enough mismatch is required")
    path = route.paths[0]
    for i, (a, b) in enumerate(route.edges()):
        length = dist(a, b)
        if length < 2 * depth + 2.6 or a[1] != b[1]:
            continue
        sign = 1 if b[0] > a[0] else -1
        for fraction in (0.5, 0.35, 0.65):
            mid = a[0] + sign * fraction * length
            for side in (1, -1):
                jog = [
                    (round(mid + sign * x, 6), round(a[1] + side * y, 6), 0)
                    for x, y in ((-0.3 - depth, 0), (-0.3, depth), (0.3, depth), (0.3 + depth, 0))
                ]
                candidate = Route(paths=[path[: i + 1] + jog + path[i + 1 :]])
                if LineString([p[:2] for p in candidate.paths[0]]).is_simple and available(
                    scene, candidate, taken
                ):
                    return candidate
    raise NoPath("No clear horizontal run for tuning")


def conductor(copper):
    return union_all([LineString([a, b]).buffer(w / 2) for _, a, b, w in copper["tracks"]])
