"""Deterministic rectilinear A* baseline on public spatial views."""

import math
from heapq import heappop, heappush

from shapely import LineString, STRtree, box, get_parts, prepare, union_all

from ..return_path.geometry import restore
from . import open_map, spatial
from .board import bend_count

EPS = 1e-6
MAX_BENDS = 10
MAX_EXPANSIONS = 8000
W_MISSING = 100.0
W_BEND = 0.05
DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _axis_coords(lo: float, hi: float, step: float, exact: tuple[float, ...]) -> list[float]:
    coords = {float(lo), float(hi), *(float(v) for v in exact)}
    if hi > lo:
        for k in range(1, int((hi - lo) / step) + 1):
            v = round(lo + k * step, 6)
            if lo < v < hi:
                coords.add(v)
    return sorted(coords)


def _h_bends(i: int, j: int, d: int, gi: int, gj: int) -> int:
    if i == gi and j == gj:
        return 0
    if d == -1:
        return 0 if (i == gi or j == gj) else 1
    if d == 0:
        return 0 if (j == gj and i < gi) else (1 if i <= gi else 2)
    if d == 1:
        return 0 if (j == gj and i > gi) else (1 if i >= gi else 2)
    if d == 2:
        return 0 if (i == gi and j < gj) else (1 if j <= gj else 2)
    return 0 if (i == gi and j > gj) else (1 if j >= gj else 2)


def _compress(grid_pts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for pt in grid_pts:
        while len(out) >= 2:
            x0, y0 = out[-2]
            x1, y1 = out[-1]
            x2, y2 = pt
            if x0 == x1 == x2 or y0 == y1 == y2:
                out.pop()
            else:
                break
        out.append(pt)
    return out


def solve(view: dict, *, legacy: bool = False) -> list[list[float]]:
    """Find a deterministic multi-bend rectilinear route on a public spatial view."""
    b = view["brief"]

    def fallback() -> list[list[float]]:
        pts = spatial.solve(view) if legacy else open_map.solve(view)
        return [[float(x), float(y)] for x, y in pts]

    ax, ay = float(b["ends"][0][0]), float(b["ends"][0][1])
    zx, zy = float(b["ends"][1][0]), float(b["ends"][1][1])
    x0, y0, x1, y1 = (float(v) for v in b["window"])
    length_limit = float(b["length_limit_mm"])
    gap_limit = float(b["gap_limit_mm"])

    if (
        (ax == zx and ay == zy)
        or not (x0 <= ax <= x1 and y0 <= ay <= y1 and x0 <= zx <= x1 and y0 <= zy <= y1)
        or abs(ax - zx) + abs(ay - zy) > length_limit + EPS
    ):
        return fallback()

    # Anchor every regime to the same grid, including a subwindow inspection.
    left, top, right, bottom = b.get("grid_window", b["window"])
    dx, dy = right - left, bottom - top
    raw_step = max(0.125, dx / 80.0, dy / 80.0, math.sqrt(dx * dy / 2500.0))
    step = math.ceil(raw_step / 0.025) * 0.025
    xs = [x for x in _axis_coords(left, right, step, (ax, zx)) if x0 <= x <= x1]
    ys = [y for y in _axis_coords(top, bottom, step, (ay, zy)) if y0 <= y <= y1]
    si, sj = xs.index(ax), ys.index(ay)
    gi, gj = xs.index(zx), ys.index(zy)
    nx, ny = len(xs), len(ys)

    win = box(x0, y0, x1, y1)
    plane = restore(view["reference"])
    excluded = restore(b["pads"])
    sup_parts = [g for g in (excluded, plane) if not g.is_empty]
    supported = union_all(sup_parts) if sup_parts else None
    if supported is not None:
        if supported.is_empty:
            supported = None
        else:
            prepare(supported)

    if legacy:
        blocked_parts = [p for p in get_parts(restore(view["blocked"])) if not p.is_empty]
        blocked_tree = STRtree(blocked_parts)

        def is_blocked(line: LineString) -> bool:
            return any(
                line.intersection(blocked_parts[idx]).length > 0.0
                for idx in blocked_tree.query(line, predicate="intersects")
            )
    else:
        blocked_map = open_map.BlockedMap(view["blocked"])

        def is_blocked(line: LineString) -> bool:
            return blocked_map.interior_length(line) > 0.0

    edge_cache: dict[tuple[tuple[int, int], tuple[int, int]], tuple[bool, float, float]] = {}

    def eval_edge(u: tuple[int, int], v: tuple[int, int]) -> tuple[bool, float, float]:
        ekey = (u, v) if u < v else (v, u)
        cached = edge_cache.get(ekey)
        if cached is not None:
            return cached
        p0 = (xs[u[0]], ys[u[1]])
        p1 = (xs[v[0]], ys[v[1]])
        edge = LineString((p0, p1))
        seg_len = abs(p1[0] - p0[0]) + abs(p1[1] - p0[1])
        if is_blocked(edge):
            res = (True, seg_len, seg_len)
        elif supported is None:
            res = (False, seg_len, seg_len)
        elif supported.covers(edge):
            res = (False, seg_len, 0.0)
        elif not supported.intersects(edge):
            res = (False, seg_len, seg_len)
        else:
            res = (False, seg_len, float(edge.difference(supported).length))
        edge_cache[ekey] = res
        return res

    h0 = abs(ax - zx) + abs(ay - zy) + W_BEND * _h_bends(si, sj, -1, gi, gj)
    heap: list[tuple[int, int, int, int, int, int, float, float, int]] = [
        (round(h0 * 1_000_000), 0, 0, si, sj, -1, 0.0, 0.0, -1)
    ]
    nodes: list[tuple[int, int, int]] = []
    visited: dict[tuple[int, int, int], list[tuple[float, float, int]]] = {}
    expansions = 0

    while heap and expansions < MAX_EXPANSIONS:
        _, _, bends, i, j, d, length, missing, prev_id = heappop(heap)
        key = (i, j, d)
        seen = visited.get(key)
        if seen is not None:
            if (
                any(
                    pl <= length + EPS and pm <= missing + EPS and pb <= bends
                    for pl, pm, pb in seen
                )
                or len(seen) >= 2
            ):
                continue
            seen.append((length, missing, bends))
        else:
            visited[key] = [(length, missing, bends)]

        cur_id = len(nodes)
        nodes.append((i, j, prev_id))
        expansions += 1

        if i == gi and j == gj:
            raw: list[tuple[int, int]] = []
            cur = cur_id
            while cur != -1:
                pi, pj, cur = nodes[cur]
                raw.append((pi, pj))
            raw.reverse()
            pts = [[xs[pi], ys[pj]] for pi, pj in _compress(raw)]
            mid = pts[1:-1]
            if len(mid) <= MAX_BENDS and len(set(map(tuple, pts))) == len(pts):
                line = LineString(pts)
                if (
                    line.is_simple
                    and win.covers(line)
                    and line.length <= length_limit + EPS
                    and bend_count(pts) <= MAX_BENDS
                    and not is_blocked(line)
                ):
                    miss = float(line.difference(excluded).difference(plane).length)
                    if miss <= gap_limit + EPS:
                        return mid
            continue

        for nd, (di, dj) in enumerate(DIRS):
            if d != -1 and nd == (d ^ 1):
                continue
            ni, nj = i + di, j + dj
            if not (0 <= ni < nx and 0 <= nj < ny):
                continue
            nb = bends + (1 if d != -1 and (nd // 2) != (d // 2) else 0)
            hb = _h_bends(ni, nj, nd, gi, gj)
            if nb + hb > MAX_BENDS:
                continue
            blocked, seg_len, seg_miss = eval_edge((i, j), (ni, nj))
            if blocked:
                continue
            nlen = length + seg_len
            hdist = abs(xs[ni] - zx) + abs(ys[nj] - zy)
            if nlen + hdist > length_limit + EPS:
                continue
            nmiss = missing + seg_miss
            if nmiss > gap_limit + EPS:
                continue
            g = nlen + W_MISSING * nmiss + W_BEND * nb
            f = g + hdist + W_BEND * hb
            heappush(
                heap,
                (round(f * 1_000_000), round(g * 1_000_000), nb, ni, nj, nd, nlen, nmiss, cur_id),
            )

    return fallback()
