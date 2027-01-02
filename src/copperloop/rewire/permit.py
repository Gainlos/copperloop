"""Read the file delta. Prose, intentions and precomputed currents are ignored."""

import math

import sexpdata as sx
from shapely import LineString, box

from ..board import child, children
from ..sheetdc import native
from ..transferlab.contract import need
from . import order

SCALE = order.UNIT


def points(item, side, path):
    need(type(side) is str and side in order.ROUTES, "branch")
    need(type(path) is list and 2 <= len(path) <= 24, "vertices")
    need(
        all(
            type(x) is list
            and len(x) == 2
            and all(type(i) is int and 0 <= i <= 2_000_000 for i in x)
            for x in path
        ),
        "coordinates",
    )
    normal, remote, _ = order.ROUTES[side]
    need(
        path[0] == order.coords(normal[0])
        and path[-1] in [order.coords(v[-1]) for v in (normal, remote)],
        "port",
    )
    need(len(set(map(tuple, path))) == len(path), "revisit")
    coords = tuple((x / SCALE, y / SCALE) for x, y in path)
    line = LineString(coords)
    need(line.is_simple and line.length <= 15, "trace_length")
    shape = line.buffer(0.10)
    need(box(*order.WORKSPACE).covers(shape), "boundary")
    need(
        all(not shape.intersects(box(*r)) and line.distance(box(*r)) > 0.10 for r in item.blocks),
        "fixture",
    )
    segments = []
    last = None
    for a, b in zip(path, path[1:], strict=False):
        dx, dy = b[0] - a[0], b[1] - a[1]
        need((dx * dy == 0 or abs(dx) == abs(dy)) and math.hypot(dx, dy) >= 1000, "direction")
        if last:
            need(last[0] * dx + last[1] * dy >= 0 and last[0] * dy != last[1] * dx, "bend")
        last = dx, dy
        segments.append(LineString([(a[0] / SCALE, a[1] / SCALE), (b[0] / SCALE, b[1] / SCALE)]))
    for i, s in enumerate(segments):
        for prev in segments[: max(0, i - 2)]:
            need(s.distance(prev) > 0.2, "self_contact")
    return coords


def build(start, item, side, path):
    current = order.route(item, side)
    line = points(item, side, path)
    tree = sx.loads(start[native.NAME].decode())
    native.alter(tree, current, line, order.ROUTES[side][2])
    return start | {native.NAME: sx.dumps(tree).encode()}


def extract(initial, files, item):
    """Require canonical KiCad edits, but accept any authorised polyline geometry."""
    need(
        type(files) is dict
        and files.keys() == initial.keys()
        and all(type(v) is bytes for v in files.values()),
        "project",
    )
    for name in initial:
        if name != native.NAME:
            need(initial[name] == files[name], "preserve_project")
    if files == initial:
        return dict(action="keep", side=None, nm=0, bends=0, path=[])
    raw = files[native.NAME]
    need(len(raw) <= len(initial[native.NAME]) + 8192, "size")
    try:
        candidate = sx.loads(raw.decode())
    except (ValueError, RecursionError, TypeError, IndexError, AssertionError) as exc:
        raise ValueError("board") from exc
    need(sx.dumps(candidate).encode() == raw, "canonical")
    for side in order.ROUTES:
        original = sx.loads(initial[native.NAME].decode())
        net = order.ROUTES[side][2]
        native.alter(original, order.route(item, side), (), net)
        n = len(original)
        if sx.dumps(candidate[:n]) != sx.dumps(original):
            continue
        changes = candidate[n:]
        need(
            1 <= len(changes) <= 23
            and all(isinstance(v, list) and v and str(v[0]) == "segment" for v in changes),
            "copper_only",
        )
        need(
            all(
                child(t, "layer")[1] == "F.Cu"
                and child(t, "width")[1] == 0.2
                and child(t, "net")[1] == net
                for t in changes
            ),
            "track",
        )
        route = [order.coords(child(changes[0], "start")[1:])] + [
            order.coords(child(t, "end")[1:]) for t in changes
        ]
        need(build(initial, item, side, route) == files, "reconstruction")
        line = points(item, side, route)
        need(line != order.route(item, side), "null_edit")
        return dict(
            action="edit",
            side=side,
            path=route,
            nm=round(LineString(line).length * 1e6),
            bends=len(line) - 2,
        )
    raise ValueError("preservation")


def protect(initial, item, edit, card):
    """An existing same-net track or via cannot be used as a shortcut."""
    if edit["action"] == "keep":
        return
    side = edit["side"]
    net = order.ROUTES[side][2]
    motion = points(item, side, edit["path"])
    line = LineString(motion)
    metal = card.metal["SENSE" if side == "plus" else "GND"]
    start, normal, remote = order.PINS[side]
    target = normal if motion[-1] == order.ROUTES[side][0][-1] else remote
    for name, shape in metal.pads.items():
        if name not in {start, target}:
            need(line.distance(shape) > 0.10, "pad_contact")
    for h in metal.holes:
        if h.terminal != target:
            from shapely import Point

            need(line.distance(Point(h.xy)) > 0.10 + h.diameter / 2, "via_contact")
    allowed = metal.pads[start].union(metal.pads[target]).buffer(0.15)
    prior = sx.loads(initial[native.NAME].decode())
    native.alter(prior, order.route(item, side), (), net)
    for seg in children(prior, "segment"):
        if child(seg, "net")[1] != net or child(seg, "layer")[1] != "F.Cu":
            continue
        fixed = LineString([child(seg, n)[1:] for n in ("start", "end")]).buffer(
            child(seg, "width")[1] / 2
        )
        overlap = fixed.intersection(line.buffer(0.1))
        need(overlap.is_empty or allowed.covers(overlap), "early_tap")
