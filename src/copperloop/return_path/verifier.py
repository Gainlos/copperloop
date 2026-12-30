"""Grade the saved PCB independently of how a planner chose its waypoints."""

from collections import Counter, defaultdict
from itertools import pairwise
from math import isclose, isfinite

from shapely import LineString, box

from ..board import child, children, read_board, refill
from ..real.dataset import error_counts
from ..routing.grade import protected
from .fixtures import ENDS, LIMIT, MARGIN, SIGNAL, WIDTH, WINDOW
from .geometry import EPS, coordinates, evaluate, ground, rings


def tracks(root):
    return [t for t in children(root, "segment") if child(t, "net")[1] == SIGNAL]


def fixed(root):
    return protected(
        [root[0], *(o for o in root[1:] if str(o[0]) != "segment" or child(o, "net")[1] != SIGNAL)],
        (),
    )


def reconstruct(edges):
    """Follow every segment once between the two pad centres, irrespective of file order."""
    neighbors = defaultdict(list)
    for a, b in edges:
        neighbors[a].append(b)
        neighbors[b].append(a)
    if not all(len(v) == (1 if k in ENDS else 2) for k, v in neighbors.items()):
        return None
    points = [ENDS[0]]
    seen = set(points)
    for _ in edges:
        nxt = [p for p in neighbors[points[-1]] if p not in seen]
        if len(nxt) != 1:
            return None
        points.append(nxt[0])
        seen.add(nxt[0])
    if points[-1] != ENDS[1]:
        return None
    line = LineString(points)
    return line if line.is_simple else None


def shape_ok(path):
    if not box(*WINDOW).covers(path):
        return False
    for (x, y), (u, v) in pairwise(path.coords):
        dx, dy = abs(x - u), abs(y - v)
        if min(dx, dy) > EPS and not isclose(dx, dy, abs_tol=EPS):
            return False
    return True


def score(path, copper, base):
    metrics = evaluate(path, copper) if path is not None else None
    checks = dict(
        **base,
        topology=path is not None,
        geometry=path is not None and shape_ok(path),
        length=path is not None and path.length <= LIMIT + EPS,
        ground=bool(metrics and metrics["common_reference"]),
        projection=bool(metrics and not metrics["projection"]["gaps"]),
        corridor=bool(
            metrics
            and not metrics["corridor"]["gaps"]
            and metrics["edge_distance_mm"] + EPS >= MARGIN
        ),
    )
    passed = all(checks.values())
    # Give partial credit only for otherwise valid routing. A failing route cannot round to 100.
    valid = all(v for k, v in checks.items() if k not in ("projection", "corridor"))
    quality = min(99.999, round(metrics["corridor"]["covered_pct"], 3)) if valid else 0
    return dict(passed=passed, score=100 if passed else quality, checks=checks, metrics=metrics)


def grade(before, submitted, folder):
    """Fresh KiCad refill. Ignore any supplied project rules, filled cache and DRC file."""
    folder.mkdir(parents=True, exist_ok=True)
    source = read_board(before)
    if submitted.stat().st_size > 1_000_000:
        raise ValueError("Expected a small coupon board")
    path = folder / "after.kicad_pcb"
    with path.open("xb") as f:
        f.write(submitted.read_bytes())
    raw = read_board(path)
    if fixed(raw) != fixed(source):
        raise ValueError("Only CLK segments may differ from the exported board")
    drc = refill(path)
    root = read_board(path)
    errors, opens = error_counts(drc)
    warnings = Counter(
        v["type"] for v in drc["violations"] if not v.get("excluded") and v["severity"] == "warning"
    )
    dangling = any(
        v["type"] in ("track_dangling", "via_dangling") and not v.get("excluded")
        for v in drc["violations"]
    )
    segments = tracks(root)
    edges = [tuple(tuple(child(t, k)[1:]) for k in ("start", "end")) for t in segments]
    if any(len(p) != 2 or not all(isfinite(n) for n in p) for e in edges for p in e):
        raise ValueError("Invalid track endpoint")
    copper = ground(root)
    checks = dict(
        drc=errors == 0,
        connected=opens == 0,
        no_dangling=not dangling,
        preserved=fixed(root) == fixed(source) and copper.equals(ground(source)),
        layer_width=all(
            child(t, "layer")[1] == "F.Cu" and child(t, "width")[1] == WIDTH for t in segments
        ),
    )
    line = reconstruct(edges)
    return dict(
        points=coordinates(line.coords) if line is not None else [],
        errors=errors,
        opens=opens,
        warnings=dict(warnings),
        plane=rings(copper),
        **score(line, copper, checks),
    )
