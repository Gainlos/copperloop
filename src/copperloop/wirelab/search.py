"""Octilinear pickup routing from public pad bounds, vias and segment data only."""

from heapq import heappop, heappush
from math import dist, hypot, sqrt

import shapely as g

DIRECTIONS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def barriers(job, layout, side, padding):
    a = job["legs"][side]
    names = (a["start"], a["shunt"])
    net = layout["pads"][names[0]]["net"]
    gap = job["width"] / 2 + padding
    fixed = [g.box(*r).buffer(gap) for r in job["no_new_copper"]]
    lands = g.union_all([g.box(*layout["pads"][k]["bounds"]) for k in names])

    def add(shape, label):
        if label == net:
            fixed.append(shape.difference(lands).buffer(gap))
        else:
            fixed.append(shape.buffer(gap + job["clearance"]))

    for k, v in layout["pads"].items():
        if k not in names:
            add(g.box(*v["bounds"]), v["net"])
    for v in layout["vias"]:
        add(g.Point(v["at"]).buffer(v["size"] / 2), v["net"])
    for t in layout["tracks"]:
        if t["branch"] != side:
            add(g.LineString((t["a"], t["b"])).buffer(t["width"] / 2), t["net"])
    obstacle = g.union_all(fixed)
    g.prepare(obstacle)
    return obstacle


def octile(a, b):
    x, y = abs(b[0] - a[0]), abs(b[1] - a[1])
    return max(x, y) + (sqrt(2) - 1) * min(x, y)


def reduced(path):
    result = []
    for q in path:
        if result and result[-1] == q:
            continue
        if len(result) > 1:
            a, b = result[-2:]
            dx, dy = b[0] - a[0], b[1] - a[1]
            ex, ey = q[0] - b[0], q[1] - b[1]
            if dx * ex + dy * ey < 0:
                return None
            if dx * ey == dy * ex:
                result.pop()
        result.append(q)
    return result


def tails(a, b):
    x, y = b[0] - a[0], b[1] - a[1]
    if x * y == 0 or abs(x) == abs(y):
        return [(b,)]
    d = min(abs(x), abs(y))
    i, j = d if x > 0 else -d, d if y > 0 else -d
    return [
        ((a[0] + i, a[1] + j), b),
        ((b[0] - i, b[1] - j), b),
        ((a[0], b[1]), b),
        ((b[0], a[1]), b),
    ]


def route(job, layout, side, *, padding=90, step=1000):
    a = job["legs"][side]
    p, q = [tuple(layout["pads"][a[k]]["at"]) for k in ("start", "shunt")]
    obstacle = barriers(job, layout, side, padding)
    xmin, ymin, xmax, ymax = job["work_area"]
    margin = job["width"] // 2
    free = {}

    def clear(a, b):
        key = (a, b)
        if key not in free:
            free[key] = not obstacle.intersects(g.LineString(key))
        return free[key]

    todo = [(octile(p, q), 0, p, -1, [p])]
    best = {(p, -1): 0}
    top = None
    last = job["maximum_length"]
    for _ in range(35000):
        if not todo:
            break
        bound, cost, xy, heading, path = heappop(todo)
        if bound > last:
            break
        if cost > best[xy, heading] + 1e-7:
            continue
        if dist(xy, q) < 23000:
            for tail in tails(xy, q):
                if not all(clear(a, b) for a, b in zip((xy, *tail), tail, strict=False)):
                    continue
                trial = reduced([*path, *tail])
                if not trial or len(trial) > job["vertices"]:
                    continue
                lengths = [dist(a, b) for a, b in zip(trial, trial[1:], strict=False)]
                if min(lengths) < job["minimum_segment"] or sum(lengths) >= last:
                    continue
                if not g.LineString(trial).is_simple:
                    continue
                last = sum(lengths)
                top = [list(r) for r in trial]
        for i, (dx, dy) in enumerate(DIRECTIONS):
            if heading >= 0 and (i - heading) % 8 in (3, 4, 5):
                continue
            x, y = xy[0] + dx * step, xy[1] + dy * step
            if min(x - xmin, y - ymin, xmax - x, ymax - y) < margin:
                continue
            nxt = x, y
            value = cost + step * hypot(dx, dy)
            f = value + octile(nxt, q)
            if f > last or value >= best.get((nxt, i), float("inf")) - 1e-7:
                continue
            if not clear(xy, nxt):
                continue
            best[nxt, i] = value
            heappush(todo, (f, value, nxt, i, [*path, nxt]))
    return top
