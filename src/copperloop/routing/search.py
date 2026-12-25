"""Bounded A* over the damaged outer layers, with direction-aware edge costs."""

from heapq import heappop, heappush
from math import floor, hypot

from pydantic import BaseModel, ConfigDict, Field
from shapely import LineString, box, intersects_xy, prepare, union_all

from .board import GAP, VIA, Route, Scene


class NoPath(ValueError):
    """The chosen grid has no remaining connection."""


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    order: list[str] = Field(min_length=2, max_length=3)
    step_mm: float = Field(default=0.2, ge=0.125, le=0.4)
    bend_cost: float = Field(default=0.25, ge=0, le=2)
    via_cost: float = Field(default=2, ge=0, le=10)


def axis(lo, hi, step, pins):
    grid = {round(lo + i * step, 6) for i in range(floor((hi - lo) / step) + 1)}
    return sorted(grid | {hi, *pins})


def simplify(points):
    path = []
    for p in points:
        if len(path) >= 2:
            a, b = path[-2:]
            if (
                a[2] == b[2] == p[2]
                and abs((p[0] - b[0]) * (b[1] - a[1]) - (p[1] - b[1]) * (b[0] - a[0])) < 1e-10
            ):
                path.pop()
        path.append(p)
    return path


class Grid:
    def __init__(self, scene: Scene, policy: Policy):
        case = scene.case
        x, y, u, v = case.window
        self.x = axis(x, u, policy.step_mm, [p[0] for p in scene.pins.values()])
        self.y = axis(y, v, policy.step_mm, [p[1] for p in scene.pins.values()])
        self.policy = policy
        self.blocked = []
        self.masks = []
        self.edges = {}
        self.via = None
        copper = [union_all([g for _, g in layer]) for layer in scene.obstacles]
        if case.barrier:
            copper[0] = copper[0].union(box(*case.barrier))
            avoid = union_all([*copper, *scene.pads.values()])
            self.via = self.mask(avoid.buffer(GAP + VIA / 2))
        for shape in copper:
            # Permit exact equality at 0.2 mm between adjacent MCU pads.
            blocked = shape.buffer(GAP + case.width / 2 - 1e-7)
            self.blocked.append(blocked)
            self.masks.append(self.mask(blocked))

    def mask(self, shape):
        prepare(shape)
        return intersects_xy(shape, self.x, [[y] for y in self.y]).tolist()

    def position(self, p):
        i, j, k = p
        return self.x[i], self.y[j], k

    def neighbors(self, node):
        if node in self.edges:
            return self.edges[node]
        i, j, k = node
        result = []
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
            a, b = i + di, j + dj
            if not (0 <= a < len(self.x) and 0 <= b < len(self.y)) or self.masks[k][b][a]:
                continue
            dx, dy = self.x[a] - self.x[i], self.y[b] - self.y[j]
            if di and dj and abs(abs(dx) - abs(dy)) > 1e-7:
                continue
            line = LineString([(self.x[i], self.y[j]), (self.x[a], self.y[b])])
            if not self.blocked[k].intersects(line):
                result.append(((a, b, k), (di, dj), hypot(dx, dy)))
        if self.via and not self.via[j][i]:
            result.append(((i, j, 1 - k), None, self.policy.via_cost))
        self.edges[node] = result
        return result

    def connect(self, start, tree):
        # Distance to the tree's bounding rectangle underestimates distance to any node.
        xs = [self.x[i] for i, _, _ in tree]
        ys = [self.y[j] for _, j, _ in tree]
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        first = (start, None)
        best = {first: 0.0}
        parent = {first: None}
        queue = [(0, 0, 0, first)]
        seq = 0
        while queue:
            _, cost, _, state = heappop(queue)
            if cost > best[state]:
                continue
            node, direction = state
            if node in tree:
                points = []
                while state:
                    points.append(state[0])
                    state = parent[state]
                return points
            for target, heading, length in self.neighbors(node):
                turn = (
                    self.policy.bend_cost if direction and heading and direction != heading else 0
                )
                score = cost + length + turn
                key = (target, heading)
                if score >= best.get(key, float("inf")) - 1e-9:
                    continue
                best[key] = score
                parent[key] = state
                x, y, _ = self.position(target)
                h = hypot(max(left - x, x - right, 0), max(top - y, y - bottom, 0))
                seq += 1
                heappush(queue, (score + h, score, seq, key))
        raise NoPath("No path at this grid spacing. Try a finer step or another pin order.")


def solve(scene: Scene, policy: Policy) -> Route:
    if sorted(policy.order) != sorted(scene.pins):
        raise ValueError("List each pin exactly once in order")
    grid = Grid(scene, policy)
    pins = [
        (grid.x.index(scene.pins[p][0]), grid.y.index(scene.pins[p][1]), 0) for p in policy.order
    ]
    tree = {pins[0]}
    paths = []
    for pin in pins[1:]:
        if pin not in tree:
            branch = grid.connect(pin, tree)
            tree.update(branch)
            paths.append(simplify(map(grid.position, branch)))
    return Route(paths=paths)
