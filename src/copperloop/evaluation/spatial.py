"""Only approximate public geometry is available to the planner, never the witness."""

from itertools import pairwise
from typing import Literal

from mcp.server.fastmcp import FastMCP
from shapely import LineString, box, union_all

from ..board import child, children
from ..planning.geometry import net, pads
from ..return_path.geometry import restore, rings
from .board import bend_count, path_for


def obstacles(board):
    root, s = board.root, board.spec
    for fp in children(root, "footprint"):
        for pad, _, shape, sides in pads(fp):
            if "F.Cu" in sides and net(pad) != s["signal"]:
                yield shape
    for obj in children(root, "segment"):
        if net(obj) != s["signal"] and child(obj, "layer")[1] == "F.Cu":
            yield LineString([child(obj, k)[1:] for k in ("start", "end")]).buffer(
                child(obj, "width")[1] / 2, quad_segs=4
            )
    from shapely import Point

    for v in children(root, "via"):
        yield Point(child(v, "at")[1:3]).buffer(child(v, "size")[1] / 2, quad_segs=4)
    for r in s["fixtures"]:
        yield box(*r)


def public(board):
    s = board.spec
    win = box(*s["window"])
    gap = s["width_mm"] / 2 + 0.2
    blocked = union_all(
        [o.buffer(gap, quad_segs=3) for o in obstacles(board) if o.distance(win) <= gap]
    )

    def clip(g):
        return rings(g.intersection(win).simplify(0.025))

    path = path_for(board.root, s["signal"])
    start = [list(p) for p in path.coords]
    if start[0] != s["ends"][0]:
        start.reverse()
    return dict(
        brief=dict(
            ends=s["ends"],
            window=s["window"],
            width_mm=s["width_mm"],
            length_limit_mm=s["length_limit_mm"],
            gap_limit_mm=s["gap_limit_mm"],
            start=start,
            pads=rings(board.mask),
        ),
        reference=clip(board.plane),
        blocked=clip(blocked),
    )


def candidates(a, b):
    x, y = a
    u, v = b
    if x == u or y == v or abs(x - u) == abs(y - v):
        yield []
    yield [[u, y]]
    yield [[x, v]]
    for i in range(0, 17):
        for sign in (-1, 1):
            for m in (x, u, (x + u) / 2):
                z = round(m + i * sign / 8, 6)
                yield [[z, y], [z, v]]
            for m in (y, v, (y + v) / 2):
                z = round(m + i * sign / 8, 6)
                yield [[x, z], [u, z]]


def solve(view):
    """Search horizontal and vertical doglegs with identical inputs for all projects."""
    b = view["brief"]
    a, z = b["ends"]
    obstacles = restore(view["blocked"])
    plane = restore(view["reference"])
    excluded = restore(b["pads"])
    win = box(*b["window"])

    def ranked():
        for mid in candidates(a, z):
            pts = [a, *mid, z]
            if any(p == q for p, q in pairwise(pts)):
                continue
            line = LineString(pts)
            if not line.is_simple or line.length > b["length_limit_mm"] or not win.covers(line):
                continue
            missing = line.difference(excluded).difference(plane).length
            crossing = line.intersection(obstacles).length
            yield (
                crossing > 0.0001,
                crossing,
                missing > b["gap_limit_mm"],
                missing,
                line.length,
                bend_count(pts),
                mid,
            )

    best = min(ranked(), default=None)
    return best[-1] if best else b["start"][1:-1]


def inspect(view, area):
    if area not in ("reference", "blocked", "both"):
        raise ValueError("Unknown map")
    return {k: view[k] for k in ("reference", "blocked") if area in (k, "both")}


def server(view, hybrid):
    mcp = FastMCP("Board window", log_level="ERROR")

    @mcp.tool()
    def inspect_window(area: Literal["reference", "blocked", "both"]) -> dict:
        """Query local connected back ground, forbidden front-centre regions, or both."""
        return inspect(view, area)

    if hybrid:

        @mcp.tool()
        def propose_route() -> dict:
            """A deterministic suggestion from the same spatial input. Does not submit."""
            return {"waypoints": solve(view)}

    return mcp
