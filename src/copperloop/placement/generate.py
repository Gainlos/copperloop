"""Derive local work orders from the netlist and courtyard geometry of a pinned PCB."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import combinations
from math import ceil, dist, floor
from random import Random

from shapely import box, union_all

from ..board import child, children
from ..planning.geometry import net, pads, perimeter
from .board import courtyard, footprint, parts, pose, ref
from .dataset import Link, Task

EDGE = 0.3
SPAN = 6.5
NAMES = {"rp2040": "RP2040", "orbit": "ORBIT", "flight": "FLIGHT", "thermo": "THERMO"}


@dataclass(frozen=True)
class LocalTask(Task):
    groups: tuple = ()
    area: tuple = ()
    wire: tuple = ()
    net_count: int = 0

    @property
    def ranges(self):
        return dict(
            area=list(self.area), gap=[0, 5], wire=list(self.wire), crowded=[2 * self.net_count, 0]
        )


def movable(fp):
    if (
        not re.fullmatch(r"[RCDL][0-9]{1,3}", ref(fp))
        or child(fp, "layer")[1] != "F.Cu"
        or any(str(o[1]) == "yes" for o in children(fp, "locked"))
    ):
        return False
    points = list(pads(fp))
    if len(points) != 2 or any(side != ["F.Cu"] for *_, side in points):
        return False
    if len({pad[1] for pad, *_ in points}) != 2:
        return False
    shape = courtyard(fp)
    p = pose(fp)
    return (
        not shape.is_empty
        and shape.equals(shape.envelope)
        and dist(shape.centroid.coords[0], (p.x, p.y)) < 1e-6
    )


def branches(root):
    """A branch is a connected component of passives with at least one fixed terminal."""
    moving = set()
    nets = defaultdict(list)
    for fp in children(root, "footprint"):
        name = ref(fp)
        if movable(fp):
            moving.add(name)
        for pad, xy, _, side in pads(fp):
            signal = net(pad)
            if signal:
                nets[signal].append((name, f"{name}.{pad[1]}", xy, side))
    graph = defaultdict(set)
    edges = []
    for signal, points in sorted(nets.items()):
        if not 2 <= len(points) <= 3 or any(p[3] != ["F.Cu"] for p in points):
            continue
        if len({p[0] for p in points}) != len(points):
            continue
        fixed = [p for p in points if p[0] not in moving]
        if len(fixed) > 1:
            continue
        # Build a short tree, rooted at the fixed pad when present.
        pending = sorted(p for p in points if p[0] in moving)
        known = fixed or [pending.pop(0)]
        tree = []
        while pending:
            d, a, b = min((dist(u[2], v[2]), u, v) for u in pending for v in known)
            if d > SPAN:
                break
            tree.append(
                (a[0], b[0], signal, Link(a[1], b[1], SPAN, 9.5 if len(points) == 2 else 14.5))
            )
            known.append(a)
            pending.remove(a)
        if pending:
            continue
        edges.extend(tree)
        for a, b, _, _ in tree:
            graph[a].add(a)
            if b in moving:
                graph[a].add(b)
                graph[b].add(a)
    seen = set()
    result = []
    for key in sorted(graph):
        if key in seen:
            continue
        members = set()
        todo = [key]
        while todo:
            n = todo.pop()
            members.add(n)
            todo.extend(graph[n] - members)
        seen.update(members)
        links = [e for e in edges if e[0] in members]
        if len(members) <= 3 and any(b not in moving for _, b, _, _ in links):
            result.append((tuple(sorted(members)), links))
    return result


def pairs(root):
    """Prefer coverage of new parts before returning to a previously sampled branch."""
    candidates = []
    for (a, left), (b, right) in combinations(branches(root), 2):
        if len(a + b) < 3:
            continue
        shapes = [courtyard(footprint(root, n)) for n in a + b]
        bounds = union_all(shapes).bounds
        x, y, u, v = bounds
        if max(u - x, v - y) > 16:
            continue
        candidates.append(((a, b), left + right, bounds, sum(s.area for s in shapes)))
    seen = set()
    while candidates:

        def priority(candidate):
            (a, b), _, (x, y, u, v), _ = candidate
            return (-len(set(a + b) - seen), (u - x) * (v - y), a, b)

        best = min(candidates, key=priority)
        candidates.remove(best)
        seen.update(sum(best[0], ()))
        yield best


def disturb(root, window, refs, seed):
    """Place the largest bodies first on a half-mm grid, away from their old centers."""
    outline = perimeter(root).buffer(-EDGE)
    occupied = union_all([s for n, s in parts(root) if n not in refs])
    x, y, u, v = window
    grid = [
        (i / 2, j / 2)
        for i in range(ceil(2 * x), floor(2 * u) + 1)
        for j in range(ceil(2 * y), floor(2 * v) + 1)
    ]
    rng = Random(seed)
    shapes = {n: courtyard(footprint(root, n)) for n in refs}
    plan = {}
    for n in sorted(refs, key=lambda r: -shapes[r].area):
        before = pose(footprint(root, n))
        left, top, right, bottom = shapes[n].bounds
        w, h = right - left, bottom - top
        if before.angle % 180:
            w, h = h, w
        rng.shuffle(grid)
        for a, c in grid:
            if dist((a, c), (before.x, before.y)) < 2:
                continue
            body = box(a - w / 2, c - h / 2, a + w / 2, c + h / 2)
            if (
                box(*window).covers(body)
                and outline.covers(body)
                and occupied.distance(body) >= 0.1
            ):
                plan[n] = (n, a, c, rng.choice((0, 180)))
                occupied = occupied.union(body)
                break
        else:
            return ()
    return tuple(plan[n] for n in refs)


def generate(root, board, seed, limit):
    x0, y0, x1, y1 = perimeter(root).bounds
    for index, (groups, edges, (x, y, u, v), area) in enumerate(pairs(root), 1):
        if index > limit:
            break
        name = f"{NAMES[board]}-{index:02}"
        window = (
            max(x0 + EDGE, floor(x) - 4),
            max(y0 + EDGE, floor(y) - 4),
            min(x1 - EDGE, ceil(u) + 4),
            min(y1 - EDGE, ceil(v) + 4),
        )
        start = disturb(root, window, sum(groups, ()), f"{seed}/{name}")
        nets = {signal: link.max_route for _, _, signal, link in edges}
        budget = sum(nets.values())
        base = LocalTask(
            name,
            name,
            "",
            window,
            start,
            tuple(e[-1] for e in edges),
            board=board,
            edge_mm=EDGE,
            groups=groups,
            net_count=len(nets),
            area=(round(7 * area, 3), round(2.5 * area, 3)),
            wire=(budget, round(0.36 * budget, 3)),
        )
        for suffix, profile, label in (("C", "compact", "紧凑"), ("S", "separate", "隔离")):
            yield replace(
                base,
                id=name + suffix,
                title=f"{name} · {label}",
                profile=profile,
                prompt=f"联合放置两组元件，优先考虑{label}。满足所有距离、试布和设计规则约束。",
            )
