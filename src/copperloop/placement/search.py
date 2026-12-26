"""Two deterministic placers that see exactly the same observation as the model."""

from dataclasses import asdict
from heapq import nsmallest
from math import ceil, dist, floor

from shapely import Polygon, box, prepare, union_all

from ..board import child, children
from .board import courtyard, footprint, parts, pins
from .dataset import LIMIT, Goal, Plan, Pose
from .trade import brief

GRID = 0.25
BEAM = 48


def observation(root, task):
    area = box(*task.window)
    moving = {}
    for name in task.refs:
        fp = footprint(root, name)
        shape = courtyard(fp)
        if not shape.equals(shape.envelope) or child(fp, "at")[3:] not in ([], [180]):
            raise ValueError(
                "Expect axis-aligned rectangular movable footprints at 0 or 180 degrees"
            )
        x, y, u, v = shape.bounds
        moving[name] = dict(
            size=[round(u - x, 6), round(v - y, 6)],
            offsets={f"{name}.{p[1]}": child(p, "at")[1:3] for p in children(fp, "pad")},
        )
    # Fixed courtyard outlines, never the original poses of the withheld components.
    obstacles = [
        dict(ref=n, outline=[[round(x, 6), round(y, 6)] for x, y in body.exterior.coords])
        for n, body in parts(root)
        if n not in task.refs and area.intersects(body)
    ]
    points = pins(root)
    nets = {points[link.pin][1] for link in task.links}
    fixed = {
        k: xy for k, (xy, n) in points.items() if n in nets and k.split(".")[0] not in task.refs
    }
    return dict(
        window=task.window,
        **({"edge_mm": task.edge_mm} if task.board != "stm32" else {}),
        moving=moving,
        obstacles=obstacles,
        fixed_pins=fixed,
        links=[{**asdict(link), "net": points[link.pin][1]} for link in task.links],
        max_span_delta=task.balance,
        max_route_delta=task.routed_balance,
        **({"trade": brief(task)} if task.profile else {}),
    )


def rotate_offset(x, y, angle):
    return {0: (x, y), 90: (y, -x), 180: (-x, -y), 270: (-y, x)}[angle]


def choices(view, name, anchor=None):
    item = view["moving"][name]
    x, y, u, v = view["window"]
    obstacles = union_all([Polygon(o["outline"]) for o in view["obstacles"]])
    prepare(obstacles)
    step = 0.025 if anchor else GRID
    if anchor:
        x0, y0 = anchor.x, anchor.y
    for angle in (anchor.angle,) if anchor else (0, 90, 180, 270):
        w, h = item["size"]
        if angle % 180:
            w, h = h, w
        offsets = {k: rotate_offset(*xy, angle) for k, xy in item["offsets"].items()}
        left, top, right, bottom = x + w / 2, y + h / 2, u - w / 2, v - h / 2
        if anchor:
            left, top = max(left, x0 - GRID), max(top, y0 - GRID)
            right, bottom = min(right, x0 + GRID), min(bottom, y0 + GRID)
        for i in range(ceil(left / step - 1e-8), floor(right / step + 1e-8) + 1):
            for j in range(ceil(top / step - 1e-8), floor(bottom / step + 1e-8) + 1):
                a, b = round(i * step, 6), round(j * step, 6)
                bounds = (a - w / 2, b - h / 2, a + w / 2, b + h / 2)
                if obstacles.intersects(
                    box(bounds[0] + 1e-8, bounds[1] + 1e-8, bounds[2] - 1e-8, bounds[3] - 1e-8)
                ):
                    continue
                points = {k: (a + dx, b + dy) for k, (dx, dy) in offsets.items()}
                yield Pose(ref=name, x=a, y=b, angle=angle), bounds, points


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def cost(view, points, goal=None):
    distances = []
    excess = 0
    for link in view["links"]:
        if link["pin"] in points and link["target"] in points:
            span = dist(points[link["pin"]], points[link["target"]])
            distances.append(span)
            cap = link["max_span"]
            if goal and goal.span_cap_mm is not None:
                cap = min(cap, goal.span_cap_mm)
            excess += max(0, span - cap)
    if len(distances) > 1:
        bound = view["max_span_delta"]
        if bound is None:
            bound = view["max_route_delta"]
        if goal and goal.balance_mm is not None:
            bound = goal.balance_mm if bound is None else min(bound, goal.balance_mm)
        if bound is not None:
            excess += max(0, max(distances) - min(distances) - bound)
    value = sum(distances)
    if distances and goal:
        if goal.objective == "balanced":
            value += max(distances) - min(distances)
        elif goal.objective == "minimax":
            value = max(distances)
    return round(excess, 6), round(value, 6)


def plans(view, mode, goal: Goal | None = None, previous=()):
    """Center-first packing, or keep the best partial placements by pin distance."""
    x, y, u, v = view["window"]
    if len(view["moving"]) > 2:
        from .joint import batch_plans

        return batch_plans(view, mode, goal, previous)
    center = ((x + u) / 2, (y + v) / 2)
    anchors = {}
    if goal and goal.scope == "refine":
        if not previous:
            raise ValueError("Local refinement needs a measured placement")
        anchors = {p.ref: p for p in previous[-1].placements}
    states = [([], [], view["fixed_pins"])]
    for name in view["moving"]:
        options = list(choices(view, name, anchors.get(name)))
        candidates = (
            (poses + [p], bounds + [rect], points | extra)
            for poses, bounds, points in states
            for p, rect, extra in options
            if not any(overlap(rect, r) for r in bounds)
        )
        if mode == "pack":
            states = nsmallest(1, candidates, key=lambda s: dist(center, (s[0][-1].x, s[0][-1].y)))
        else:
            states = nsmallest(BEAM, candidates, key=lambda s: cost(view, s[2], goal))
    candidates = [Plan(placements=poses) for poses, _, _ in states]
    return [p for p in candidates if p not in previous][:LIMIT]


def solve_goal(view, goal, history):
    previous = [Plan.model_validate(a["plan"]) for a in history]
    choices = plans(view, "search", goal, previous)
    if not choices:
        raise ValueError("No new placement for this search")
    return choices[0]
