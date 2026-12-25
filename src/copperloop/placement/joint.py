"""Batch candidate evaluation for ten-part layouts. Only public observations are used."""

from math import ceil, floor

import numpy as np
from shapely import Polygon, box, intersects, prepare, union_all

from .dataset import LIMIT, JointGoal, Plan, Pose
from .search import BEAM, GRID, rotate_offset


def lattice(window, size, obstacles, anchor=None):
    """Positions, angles and clearance rectangles for one centered footprint size."""
    x, y, u, v = window
    step = 0.025 if anchor else GRID
    tables = []
    for angle in (anchor.angle,) if anchor else (0, 90, 180, 270):
        w, h = size if angle % 180 == 0 else size[::-1]
        left, top, right, bottom = x + w / 2, y + h / 2, u - w / 2, v - h / 2
        if anchor:
            left, top = max(left, anchor.x - GRID), max(top, anchor.y - GRID)
            right, bottom = min(right, anchor.x + GRID), min(bottom, anchor.y + GRID)
        xs = np.arange(ceil(left / step - 1e-8), floor(right / step + 1e-8) + 1) * step
        ys = np.arange(ceil(top / step - 1e-8), floor(bottom / step + 1e-8) + 1) * step
        a, b = np.round(np.repeat(xs, len(ys)), 6), np.round(np.tile(ys, len(xs)), 6)
        bounds = np.array([a - w / 2, b - h / 2, a + w / 2, b + h / 2])
        free = ~intersects(obstacles, box(*(bounds + np.array([[1e-8], [1e-8], [-1e-8], [-1e-8]]))))
        tables.append(np.array([a, b, np.full(len(a), angle), *bounds])[:, free])
    return np.concatenate(tables, axis=1)


def filter_occupied(table, rectangles):
    mask = np.ones(table.shape[1], dtype=bool)
    for x, y, u, v in rectangles:
        mask &= (
            (table[3] >= u - 1e-8)
            | (table[4] >= v - 1e-8)
            | (table[5] <= x + 1e-8)
            | (table[6] <= y + 1e-8)
        )
    return np.flatnonzero(mask)


def rank(view, points, goal):
    """Vectorize exactly the span constraints and objectives over a free pose set."""
    spans = []
    excess = 0
    for link in view["links"]:
        if link["pin"] not in points or link["target"] not in points:
            continue
        x, y = points[link["pin"]]
        u, v = points[link["target"]]
        d = np.hypot(x - u, y - v)
        spans.append(d)
        cap = link["max_span"]
        if goal and goal.span_cap_mm is not None:
            cap = min(goal.span_cap_mm, cap)
        excess = excess + np.maximum(0, d - cap)
    if not spans:
        return 0.0, 0.0
    value = sum(spans)
    if goal:
        largest, smallest = spans[0], spans[0]
        for s in spans[1:]:
            largest = np.maximum(largest, s)
            smallest = np.minimum(smallest, s)
        if goal.balance_mm is not None:
            excess += np.maximum(0, largest - smallest - goal.balance_mm)
        if goal.objective == "minimax":
            value = largest
        if goal.objective == "balanced":
            value += largest - smallest
    return excess, value


def top(excess, value, indices, width):
    """Stable lexicographic top-k. Break equal cost by angle and grid order."""
    dimensions = (len(indices),)
    penalties, scores = [np.broadcast_to(np.round(s, 6), dimensions) for s in (excess, value)]
    best = np.lexsort((scores, penalties))[:width]
    for j in best:
        yield (float(penalties[j]), float(scores[j])), indices[j]


def placement_order(view, mode, goal):
    moving = view["moving"]
    if mode == "pack":
        return sorted(moving, key=lambda n: -moving[n]["size"][0] * moving[n]["size"][1])
    order = list(moving)
    if isinstance(goal, JointGoal):
        goal.check(moving)
        order = list(dict.fromkeys([*goal.first, *moving]))
    # Delay unanchored parts until a linked pad has a position.
    known = {p.split(".")[0] for p in view["fixed_pins"]}
    edges = [(link["pin"].split(".")[0], link["target"].split(".")[0]) for link in view["links"]]
    result = []
    while order:
        ready = {a for a, b in edges if b in known} | {b for a, b in edges if a in known}
        name = next((r for r in order if r in ready), None)
        if name is None:
            raise ValueError("Every group must connect to at least one fixed terminal")
        result.append(name)
        known.add(name)
        order.remove(name)
    return result


def batch_plans(view, mode, goal, previous):
    if goal and goal.scope == "refine" and not previous:
        raise ValueError("Local refinement needs a measured placement")
    anchors = {p.ref: p for p in previous[-1].placements} if goal and goal.scope == "refine" else {}
    window = view["window"]
    x, y, u, v = window
    fixed = union_all([Polygon(o["outline"]) for o in view["obstacles"]])
    prepare(fixed)
    tables = {}
    states = [([], [], view["fixed_pins"])]
    for name in placement_order(view, mode, goal):
        part = view["moving"][name]
        key = (tuple(part["size"]), anchors.get(name))
        if key not in tables:
            tables[key] = lattice(window, key[0], fixed, key[1])
        table = tables[key]
        offsets = {}
        for pin, xy in part["offsets"].items():
            lookup = np.array([rotate_offset(*xy, a) for a in (0, 90, 180, 270)])
            offsets[pin] = table[:2] + lookup[table[2].astype(int) // 90].T
        width = 1 if mode == "pack" else BEAM
        candidates = []
        for state in states:
            poses, rects, points = state
            indices = filter_occupied(table, rects)
            if not len(indices):
                continue
            if mode == "pack":
                costs = (
                    0.0,
                    np.hypot(table[0, indices] - (x + u) / 2, table[1, indices] - (y + v) / 2),
                )
            else:
                coords = points | {p: (a[indices], b[indices]) for p, (a, b) in offsets.items()}
                costs = rank(view, coords, goal)
            candidates.extend((cost, j, state) for cost, j in top(*costs, indices, width))
        states = []
        for _, i, (poses, rects, points) in sorted(candidates, key=lambda row: row[0])[:width]:
            pose = Pose(ref=name, x=table[0, i], y=table[1, i], angle=int(table[2, i]))
            pins = {p: tuple(xy[:, i]) for p, xy in offsets.items()}
            states.append(([*poses, pose], [*rects, table[3:, i]], points | pins))
        if not states:
            raise ValueError(f"No free joint placement at {name}")
    index = {name: i for i, name in enumerate(view["moving"])}
    options = [Plan(placements=sorted(poses, key=lambda p: index[p.ref])) for poses, _, _ in states]
    return [p for p in options if p not in previous][:LIMIT]
