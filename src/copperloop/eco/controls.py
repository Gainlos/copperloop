"""Scripted calibration submissions. The grader never imports these controls."""

from copy import deepcopy

from shapely import LineString, union_all

from ..board import child, children
from ..placement.board import footprint, move, pins
from ..planning.geometry import net, pads
from ..routing.board import Scene
from ..routing.search import NoPath, Policy, solve

MODES = ("noop", "move", "reroute", "selective")


def metal(track):
    return LineString([child(track, k)[1:] for k in ("start", "end")])


def extend(tracks, old, new):
    """Extend a collinear terminal in its original direction, keeping the other end."""
    for track in tracks:
        for a, b in (("start", "end"), ("end", "start")):
            if tuple(child(track, a)[1:]) != old:
                continue
            start = child(track, b)[1:]
            if LineString([start, new]).covers(LineString([start, old])):
                result = deepcopy(tracks)
                child(result[tracks.index(track)], a)[1:] = new
                return result
    return None


def propose(board, order, mode):
    if mode not in MODES:
        raise ValueError("Unknown ECO control")
    if mode == "noop":
        return board, None
    moved = move(board, order.placement, order.plan)
    if mode == "move":
        return moved, None
    root = [board[0], *(o for o in moved[1:] if str(o[0]) != "segment" or net(o) not in order.nets)]
    pending = []
    before = pins(board)
    for c in order.routes:
        tracks = [s for s in children(board, "segment") if net(s) == c.signal]
        if mode == "selective":
            pad, xy, shape, _ = next(
                p for p in pads(footprint(moved, order.target.ref)) if net(p[0]) == c.signal
            )
            trace = union_all([metal(t).buffer(c.width / 2) for t in tracks])
            if order.frozen_net == c.signal and shape.intersects(trace):
                root.extend(tracks)
                continue
            if order.frozen_net == c.signal:
                return board, c.signal
            old = before[f"{order.target.ref}.{pad[1]}"][0]
            retained = extend(tracks, old, xy)
            if retained:
                root.extend(retained)
                continue
        pending.append(c)
    for c in pending:
        scene = Scene(root, c)
        try:
            solve(scene, Policy(order=sorted(scene.pins))).append_to(root, c)
        except NoPath:
            continue
    return root, None
