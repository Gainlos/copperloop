"""Deterministic two-layer rectilinear tree routing on a 1.27 mm grid."""

from functools import lru_cache
from heapq import heapify, heappop, heappush

_WIDTH = 77
_HEIGHT = 61
_N = _WIDTH * _HEIGHT
_LAYERS = ("F.Cu", "B.Cu")
_STEPS = (1, -1, _WIDTH, -_WIDTH)
_BORDER = (
    bytes(int(p % _WIDTH in (0, _WIDTH - 1) or p // _WIDTH in (0, _HEIGHT - 1)) for p in range(_N))
    * 2
)
_CROSS = tuple(p + _N for p in range(_N)) + tuple(range(_N))
_NEIGHBORS = tuple(tuple(p + d for d in _STEPS) for p in range(2 * _N))
_STEP = 4
_TURN = 1
_VIA = 18 * _STEP


@lru_cache(maxsize=64)
def _distance(target):
    """Obstacle-free lower bound to a through-hole pad on either layer."""
    y, x = divmod(target, _WIDTH)
    return tuple(_STEP * (abs(p % _WIDTH - x) + abs(p // _WIDTH - y)) for p in range(_N)) * 2


def _inputs(nets):
    if type(nets) is not dict or not nets or len(nets) > 8:
        raise ValueError("nets")
    pads = {}
    reserved = bytearray(2 * _N)
    for name, points in nets.items():
        if (
            type(name) is not str
            or len(name) != 2
            or name[0] not in "RCD"
            or name[1] not in ("012345678" if name[0] == "D" else "012")
            or type(points) is not list
            or not 2 <= len(points) <= 4
        ):
            raise ValueError("net")
        pads[name] = []
        for point in points:
            if type(point) is not list or len(point) != 2 or any(type(x) is not int for x in point):
                raise ValueError("pad")
            x, y = point
            p = x + _WIDTH * y
            if not (2 <= x < _WIDTH - 2 and 2 <= y < _HEIGHT - 2) or reserved[p]:
                raise ValueError("clearance")
            # PTH-to-PTH pitch must reach 2.05 mm even on diagonals.
            for dx in (-1, 0, 1):
                for dy in (-_WIDTH, 0, _WIDTH):
                    reserved[p + dx + dy] = 1
            pads[name].append(p)
    return {name: sorted(pads[name]) for name in sorted(pads)}


def _obstacles(pads):
    # On either layer pad-to-trace needs 1.30 mm and pad-to-via 1.55 mm.
    # The four axial neighbours (1.27 mm) are too close; diagonals are safe.
    keepout = {}
    via = bytearray(2 * _N)
    for name, nodes in pads.items():
        keepout[name] = tuple(
            p + offset + plane for p in nodes for offset in (0, *_STEPS) for plane in (0, _N)
        )
        for p in keepout[name]:
            via[p] = 1
    forbidden = {
        name: tuple(p for net, points in keepout.items() if net != name for p in points)
        for name in pads
    }
    return via, forbidden


def _path(tree, goal, blocked, via):
    """Multi-source A* from any connected copper to the new terminal."""
    h = _distance(goal)
    cost = [10**8] * (2 * _N)
    parent = [-1] * (2 * _N)
    heap = [(h[p], h[p], p) for p in tree]
    heapify(heap)
    for p in tree:
        cost[p] = 0
    while heap:
        f, remaining, node = heappop(heap)
        g = f - remaining
        if g != cost[node]:
            continue
        if not remaining:
            path = [node]
            while parent[node] != -1:
                node = parent[node]
                path.append(node)
            return path
        prev = parent[node]
        straight = 2 * node - prev if prev >= 0 and abs(node - prev) != _N else None
        for q in _NEIGHBORS[node]:
            if blocked[q]:
                continue
            value = g + _STEP + (_TURN if straight is not None and q != straight else 0)
            if value < cost[q]:
                cost[q] = value
                parent[q] = node
                heappush(heap, (value + h[q], h[q], q))
        q = _CROSS[node]
        if not via[node] and not blocked[q] and g + _VIA < cost[q]:
            cost[q] = g + _VIA
            parent[q] = node
            heappush(heap, (cost[q] + remaining, remaining, q))
    return None


def _tree(points, blocked, via, start):
    seed = points[start]
    copper = {seed, seed + _N}
    pending = set(points) - {seed}
    edges = []
    while pending:
        goal = min(pending, key=lambda p: (min(map(_distance(p).__getitem__, copper)), p))
        path = _path(copper, goal, blocked, via)
        if path is None:
            return None
        edges.extend(zip(path, path[1:], strict=False))
        copper.update(path)
        # A plated hole reached along a branch provides a free layer change.
        for p in tuple(pending):
            if p in copper or p + _N in copper:
                copper.update((p, p + _N))
                pending.remove(p)
    return copper, edges


def _xy(p):
    return [p % _WIDTH, p % _N // _WIDTH]


def _segments(edges, pads):
    tracks, vias = [], []
    for net in pads:
        adjacent = {}
        terminals = set(pads[net])
        for a, b in edges[net]:
            if abs(a - b) == _N:
                vias.append([net, *_xy(a)])
                terminals.add(a % _N)
            else:
                adjacent.setdefault(a, []).append(b)
                adjacent.setdefault(b, []).append(a)
        # Keep true endpoints at all branches, bends, vias and pads.
        joints = {
            p
            for p, row in adjacent.items()
            if len(row) != 2 or sum(row) != 2 * p or p % _N in terminals
        }
        for p in sorted(joints):
            for q in sorted(adjacent[p]):
                if q <= p:
                    continue
                direction = q - p
                while q not in joints:
                    q += direction
                tracks.append([net, _LAYERS[p // _N], *_xy(p), *_xy(q)])
    return dict(tracks=tracks, vias=sorted(vias))


def _attempt(pads, order, via, forbidden, start):
    used = bytearray(_BORDER)
    trees = {}
    for net in order:
        blocked = used.copy()
        for p in forbidden[net]:
            blocked[p] = 1
        tree = _tree(pads[net], blocked, via, start[net])
        if tree is None:
            return None
        trees[net] = tree
        for p in tree[0]:
            used[p] = 1
    return trees


def _quality(trees):
    # Score in grid steps. Every via trades against 18 steps of wire.
    count = sum(abs(a - b) == _N for _, edges in trees.values() for a, b in edges)
    length = sum(len(edges) for _, edges in trees.values()) - count
    return (length + 18 * count, count, length)


def _improve(pads, trees, via, forbidden):
    """Rip up one net at a time, retaining the previous layout unless improved."""
    for order in (list(pads), list(reversed(pads))):
        changed = False
        for name in order:
            if len(pads[name]) == 2:
                continue
            blocked = bytearray(_BORDER)
            for p in forbidden[name]:
                blocked[p] = 1
            for other, (copper, _) in trees.items():
                if other != name:
                    for p in copper:
                        blocked[p] = 1
            for start in range(len(pads[name])):
                alt = _tree(pads[name], blocked, via, start)
                if alt is not None and _quality({name: alt}) < _quality({name: trees[name]}):
                    trees[name] = alt
                    changed = True
        if not changed:
            break


def _escape(pads):
    """Construct a channel route for the panel if all greedy trees get stuck.

    Each connector net takes its own horizontal front trunk between connector
    and keys. Back-side columns are assigned by geometry alone. Process rows
    toward the bottom, retiring every column touched by an earlier breakout.
    """
    groups = {k: v for k, v in pads.items() if len(v) > 2}
    if not groups:
        return None
    sockets = {v[0] for v in groups.values()}
    ys = {p // _WIDTH for p in sockets}
    body = {p for points in pads.values() for p in points} - sockets
    if len(ys) != 1 or min(p // _WIDTH for p in body) - min(ys) < len(groups) + 3:
        return None
    body_rows = sorted({p // _WIDTH for p in body})
    if any(b - a < 2 for a, b in zip(body_rows, body_rows[1:], strict=False)):
        return None
    tracks, vias = [], []
    for net, pins in pads.items():
        if len(pins) == 2:
            a, b = pins
            if a // _WIDTH != b // _WIDTH or b - a != 2:
                return None
            tracks.append([net, "F.Cu", *_xy(a), *_xy(b)])
    top = min(ys)
    levels = {net: top + 2 + i for i, net in enumerate(groups)}
    lanes = {net: [points[0] % _WIDTH] for net, points in groups.items()}
    free = set(range(1, _WIDTH - 1)) - {p % _WIDTH for p in sockets}
    free -= {p % _WIDTH + d for p in body for d in (-1, 0, 1)}
    for net, (x,) in lanes.items():
        tracks.append([net, "B.Cu", x, top, x, levels[net]])
    for p, net in sorted((p, net) for net, pins in groups.items() for p in pins[1:]):
        x, y = _xy(p)
        options = sorted(free, key=lambda a: (abs(x - a), a))
        for col in options:
            lo, hi = sorted((col, x))
            if all(q == p or q // _WIDTH != y or not lo - 1 <= q % _WIDTH <= hi + 1 for q in body):
                break
        else:
            return None
        free.difference_update(range(lo, hi + 1))
        lanes[net].append(col)
        tracks.extend([[net, "B.Cu", x, y, col, y], [net, "B.Cu", col, y, col, levels[net]]])
    for net, y in levels.items():
        row = sorted(lanes[net])
        vias.extend([net, x, y] for x in row)
        tracks.extend([net, "F.Cu", a, y, b, y] for a, b in zip(row, row[1:], strict=False))
    return dict(tracks=tracks, vias=vias)


def route(nets: dict[str, list[list[int]]]) -> dict:
    """Route two-layer through-hole nets, using integer 1.27 mm grid steps."""
    pads = _inputs(nets)
    via, forbidden = _obstacles(pads)
    first = {n: 0 for n in pads}
    central = {
        n: min(range(len(ps)), key=lambda i: sum(_distance(ps[i])[p] for p in ps))
        for n, ps in pads.items()
    }
    last = {n: len(ps) - 1 for n, ps in pads.items()}
    spread = {n: sum(_distance(p)[q] for p in ps for q in ps) for n, ps in pads.items()}
    # Route local two-pin links before the longer trees. Vary the order and
    # seed without relying on insertion order, timing or random choices.
    orderings = (
        lambda n: n,
        lambda n: (n[0] != "R", n),
        lambda n: (n[0], -int(n[1])),
        lambda n: (n[0] != "R", -int(n[1])),
        lambda n: (n[1], n[0]),
        lambda n: (n[1], n[0] != "R"),
        lambda n: spread[n],
        lambda n: -spread[n],
    )
    orders = dict.fromkeys(
        tuple(sorted(pads, key=lambda n: (len(pads[n]), order(n)))) for order in orderings
    )
    candidates = {}
    for order in orders:
        for start in (first, central, last):
            attempt = _attempt(pads, order, via, forbidden, start)
            if attempt is not None:
                candidates.setdefault(_quality(attempt), attempt)
    if not candidates:
        fallback = _escape(pads)
        if fallback is None:
            raise ValueError("unroutable")
        return fallback
    finalists = [candidates[key] for key in sorted(candidates)[:2]]
    for trees in finalists:
        _improve(pads, trees, via, forbidden)
    best = min(finalists, key=_quality)
    return _segments({n: tree[1] for n, tree in best.items()}, pads)
