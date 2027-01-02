"""Bounded search for back-side monitor cells using only the supplied PCB and net names.

The old ground fill is a conservative placement mask. Refill and check the resulting
board independently. No net-specific placement, component values or grade feedback.
"""

import math
from collections import defaultdict
from itertools import product

import numpy as np
import shapely as sh
from sexpdata import loads
from shapely import LineString, MultiPoint, Point, box, union_all

from ..board import child, children, polygon
from .board import VIA_MM, WIRE_MM, place
from .contract import need

BUDGET = 131_072
_STEP = 0.25
_X0, _Y0, _X1, _Y1 = -0.655, -0.73, 5.15, 2.73  # cell envelope relative to input pad
_ORIENTATIONS = tuple(product((0, 90, 180, 270), (-1, 1)))
_LAYERS = ("F.Cu", "B.Cu")


class _Exhausted(Exception):
    pass


def _charge(stats, key, amount=1):
    if stats["used"] + amount > stats["budget"]:
        raise _Exhausted
    stats["used"] += amount
    stats["work"][key] += amount


def _value(row, key):
    values = children(row, key)
    return values[0][1] if values else None


def _position(origin, obj, key="at"):
    return place(origin, *child(obj, key)[1:3])


def _box(center, size, at):
    x, y = center
    w, h = size
    if len(at) > 2 and at[2] % 180:
        w, h = h, w
    return box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)


def _graphic(origin, obj):
    tag = str(obj[0])
    if tag in ("fp_text", "property", "gr_text"):
        txt = obj[1] if tag == "gr_text" else obj[2]
        w, h = child(child(child(obj, "effects"), "font"), "size")[1:]
        return _box(
            _position(origin, obj), [w * (len(txt) + 1) * 1.1, h * 1.6], child(obj, "at")[1:]
        )
    if tag == "fp_circle":
        center = _position(origin, obj, "center")
        return Point(center).buffer(math.dist(center, _position(origin, obj, "end")) + 0.08)
    if tag == "fp_poly":
        pts = [place(origin, *x[1:3]) for x in children(child(obj, "pts"), "xy")]
    else:
        pts = [_position(origin, obj, k) for k in ("start", "mid", "end") if children(obj, k)]
    return MultiPoint(pts).envelope.buffer(0.08)


def _mask(areas):
    result = union_all(areas)
    sh.prepare(result)
    return result


def _outline(board):
    edges = [
        r for r in board[1:] if str(r[0]).startswith("gr_") and _value(r, "layer") == "Edge.Cuts"
    ]
    if len(edges) == 1 and str(edges[0][0]) == "gr_rect":
        return box(*child(edges[0], "start")[1:], *child(edges[0], "end")[1:])
    # On convex boards, chords through the corner-arc midpoints stay on the inside.
    pts = [[child(e, k)[1:] for k in ("start", "mid", "end") if children(e, k)] for e in edges]
    need(pts and all(len(p) >= 2 for p in pts), "unsupported_outline")
    hull = MultiPoint([p for path in pts for p in path]).convex_hull
    need(all(hull.boundary.covers(LineString(p)) for p in pts), "nonconvex_outline")
    return hull


def _scan(pcb):
    board = loads(pcb.decode())
    layers = {r[1] for r in child(board, "layers")[1:] if r[1].endswith(".Cu")}
    need(layers == set(_LAYERS) and not children(board, "arc"), "unsupported_board")
    sides = {layer: dict(fixed=[], tracks=[], thru=[], power=[]) for layer in _LAYERS}
    front, back = sides["F.Cu"], sides["B.Cu"]
    graphics, ground = [], []
    pads = defaultdict(list)
    for fp in children(board, "footprint"):
        at = child(fp, "at")[1:]
        need(len(at) == 2 or at[2] % 90 == 0, "unsupported_rotation")
        origin = [*at[:2], at[2] % 360 if len(at) > 2 else 0]
        for pad in children(fp, "pad"):
            xy = _position(origin, pad)
            size = child(pad, "size")[1:]
            geom = (
                Point(xy).buffer(size[0] / 2)
                if str(pad[3]) == "circle"
                else _box(xy, size, child(pad, "at")[1:])
            )
            copper = child(pad, "layers")[1:]
            net = _value(pad, "net")
            if net and "F.Cu" in copper and fp[1].startswith("Resistor_SMD:"):
                pads[net].append(tuple(xy))
            for layer, side in sides.items():
                if layer in copper or "*.Cu" in copper:
                    side["fixed"].append(("pad", net, geom))
                    if "*.Cu" in copper:
                        side["thru"].append((net, tuple(xy)))
        courts = []
        for obj in fp[2:]:
            layer = _value(obj, "layer")
            if layer in sides and str(obj[0]).startswith("fp_"):
                sides[layer]["fixed"].append(("graphic", None, _graphic(origin, obj)))
            if layer == "B.CrtYd" or (layer == "F.CrtYd" and fp[1].startswith("MountingHole:")):
                courts.append(_graphic(origin, obj))
            if layer == "B.SilkS" and not children(obj, "hide"):
                graphics.append(_graphic(origin, obj))
        if courts:
            graphics.append(union_all(courts).envelope)
        for zone in children(fp, "zone"):
            if children(zone, "keepout"):
                # KiCad 10 stores footprint rule area vertices in board coordinates.
                for side in sides.values():
                    side["fixed"].append(("keepout", None, polygon(child(zone, "polygon"))))
    for row in children(board, "gr_text"):
        if _value(row, "layer") == "B.SilkS":
            graphics.append(_graphic((0, 0, 0), row))
    for row in children(board, "segment"):
        side = sides[_value(row, "layer")]
        line = LineString([child(row, k)[1:] for k in ("start", "end")])
        net = _value(row, "net")
        side["fixed"].append(("wire", net, line.buffer(_value(row, "width") / 2)))
        side["tracks"].append((net, line))
    for row in children(board, "via"):
        center = tuple(child(row, "at")[1:3])
        for side in sides.values():
            side["fixed"].append(
                ("via", _value(row, "net"), Point(center).buffer(_value(row, "size") / 2))
            )
            side["thru"].append((_value(row, "net"), center))
    for zone in children(board, "zone"):
        if children(zone, "keepout"):
            for side in sides.values():
                side["fixed"].append(("keepout", None, polygon(child(zone, "polygon"))))
            continue
        layer = _value(zone, "layer")
        fill = union_all([polygon(row) for row in children(zone, "filled_polygon")])
        if layer == "B.Cu" and _value(zone, "net") == "GND":
            ground.append(fill)
        elif _value(zone, "net") != "GND":
            sides[layer]["power"].append(fill)
    back["inner"] = _outline(board).buffer(-0.5)
    back["ground"] = _mask(ground)
    back["blocked"] = _mask(graphics + [geom.buffer(0.2) for _, _, geom in back["fixed"]])
    for side in sides.values():
        side["power"] = _mask(side["power"])
    return front, back, pads


def _taps(net, front, back, pads, stats):
    existing = {xy for n, xy in back["thru"] if n == net}
    existing.update(tuple(xy) for n, line in back["tracks"] if n == net for xy in line.coords)
    if existing:
        _charge(stats, "taps", len(existing))
        return [dict(tap=list(xy), via=False, stub=None) for xy in sorted(existing)]
    # Probe vias on front signal segments, then short horizontal, vertical or 45° stubs.
    via_mask = _mask(
        [
            geom.buffer(0.36 if kind == "pad" and n == net else 0.505)
            for side in (front, back)
            for kind, n, geom in side["fixed"]
            if not (kind == "wire" and n == net)
        ]
    )
    stub_mask = _mask([g.buffer(0.305) for _, n, g in front["fixed"] if n != net])
    candidates = []
    for n, line in front["tracks"]:
        if n == net:
            count = math.ceil(line.length / 0.1) + 1
            _charge(stats, "taps", count)
            candidates.extend(
                ([round(k, 6) for k in line.interpolate(t, normalized=True).coords[0]], None)
                for t in np.linspace(0, 1, count)
            )
    for center in sorted(pads[net]):
        for dx, dy in product((-1, 0, 1), repeat=2):
            if dx or dy:
                for step in range(9, 19, 2):
                    _charge(stats, "taps")
                    candidates.append(
                        (place((*center, 0), dx * step / 10, dy * step / 10), list(center))
                    )
    result = []
    for xy, stub in candidates:
        pt = Point(xy)
        if via_mask.intersects(pt) or not back["inner"].covers(pt.buffer(VIA_MM / 2)):
            continue
        if not front["power"].is_empty and pt.distance(front["power"]) <= 0.5:
            continue
        if stub:
            lead = LineString([stub, xy])
            if stub_mask.intersects(lead) or (
                not front["power"].is_empty and lead.distance(front["power"]) <= 0.3
            ):
                continue
        result.append(dict(tap=xy, via=True, stub=stub))
    return result


def _grid(back, stats):
    """Charge both landscape and portrait masks before allocating the arrays."""
    a, b, c, d = back["inner"].bounds
    nx, ny = math.ceil((c - a) / _STEP), math.ceil((d - b) / _STEP)
    _charge(stats, "grid", 2 * nx * ny)
    x, y = np.meshgrid(a + np.arange(nx) * _STEP, b + np.arange(ny) * _STEP)
    cells = []
    for dx, dy in ((_X1 - _X0, _Y1 - _Y0), (_Y1 - _Y0, _X1 - _X0)):
        rects = sh.box(x.ravel(), y.ravel(), x.ravel() + dx, y.ravel() + dy)
        free = (
            sh.covers(back["inner"], rects)
            & sh.covers(back["ground"], rects)
            & ~sh.intersects(back["blocked"], rects)
        )
        cells.append(rects[free])
    candidates = []
    for angle, sign in _ORIENTATIONS:
        low = place((0, 0, angle), _X0, sign * _Y0)
        high = place((0, 0, angle), _X1, sign * _Y1)
        for region in cells[int(angle % 180 != 0)]:
            x, y = region.bounds[:2]
            xy = [round(x - min(low[0], high[0]), 6), round(y - min(low[1], high[1]), 6)]
            candidates.append((xy, angle, sign, region))
    return candidates


def _option(tap, trace, area, origin, sign, bends):
    # Half the pairwise gap (0.11 mm per side) in addition to physical copper.
    occupied = area.union(trace.buffer(WIRE_MM / 2 + 0.11)).union(
        Point(tap["tap"]).buffer(VIA_MM / 2 + 0.11)
    )
    length = trace.length
    if tap["stub"]:
        stub = LineString([tap["stub"], tap["tap"]])
        occupied = occupied.union(stub.buffer(WIRE_MM / 2 + 0.11))
        length += stub.length
    channel = dict(**tap, origin=origin, sign=sign, bends=bends)
    return round(length, 6), occupied, channel


def _options(net, taps, back, stats):
    avoid = _mask(
        [g.buffer(0.305) for _, n, g in back["fixed"] if n != net] + [back["power"].buffer(0.30)]
    )
    old = _mask([line for n, line in back["tracks"] if n == net])
    results = []
    for tap in taps:
        start = tap["tap"]
        for angle, sign in _ORIENTATIONS:
            for step in range(5, 53, 2):
                _charge(stats, "straight")
                xy = place((*start, angle), step * _STEP, 0)
                trace = LineString([start, xy])
                if (
                    avoid.intersects(trace)
                    or not back["inner"].covers(trace)
                    or trace.intersection(old).length
                ):
                    break
                origin = [*xy, angle]
                region = box(*place(origin, _X0, sign * _Y0), *place(origin, _X1, sign * _Y1))
                if not back["inner"].covers(region):
                    break
                if back["ground"].covers(region) and not back["blocked"].intersects(region):
                    results.append(_option(tap, trace, region, origin, sign, []))
                    break
    if results or not taps:
        return results
    # A single bend can reach free areas off the signal's principal axes.
    if "grid" not in back:
        back["grid"] = _grid(back, stats)
    for tap in taps[:12]:
        start = tap["tap"]
        for xy, angle, sign, region in sorted(back["grid"], key=lambda c: math.dist(c[0], start)):
            if not 1.2 <= math.dist(start, xy) <= 20:
                continue
            dx, dy = xy[0] - start[0], xy[1] - start[1]
            run = min(abs(dx), abs(dy))
            sx, sy = math.copysign(run, dx), math.copysign(run, dy)
            for x, y in (
                (start[0] + sx, start[1] + sy),
                (xy[0] - sx, xy[1] - sy),
                (start[0], xy[1]),
                (xy[0], start[1]),
            ):
                bend = [round(x, 6), round(y, 6)]
                if bend in (start, xy):
                    continue
                _charge(stats, "bent")
                trace = LineString([start, bend, xy])
                if avoid.intersects(trace) or trace.intersection(old).length:
                    continue
                if trace.difference(Point(xy).buffer(1.05)).intersects(region):
                    continue
                results.append(_option(tap, trace, region, [*xy, angle], sign, [bend]))
                if len(results) == 50:
                    return results
                break
    return results


def solve(pcb: bytes, sources: list[str], budget: int = BUDGET) -> dict:
    """Return geometry only. Work consists of tap, route, grid and joint trials."""
    need(type(budget) is int and 0 <= budget <= 1_048_576, "invalid_placement_budget")
    need(
        isinstance(sources, (list, tuple))
        and 1 <= len(sources) <= 2
        and all(isinstance(s, str) and s and s != "GND" for s in sources)
        and len(set(sources)) == len(sources),
        "invalid_sources",
    )
    stats = dict(
        budget=budget,
        used=0,
        status="budget_exhausted",
        choices=[],
        work=dict.fromkeys(("taps", "straight", "grid", "bent", "joint"), 0),
    )
    result = dict(channels=None, stats=stats)
    if not budget:
        return result
    front, back, pads = _scan(pcb)
    if back["ground"].is_empty or back["inner"].is_empty:
        stats["status"] = "no_ground_mask"
        return result
    choices = []
    try:
        for net in sources:
            taps = _taps(net, front, back, pads, stats)
            layouts = _options(net, taps, back, stats)
            stats["choices"].append(dict(source=net, taps=len(taps), placements=len(layouts)))
            if not layouts:
                stats["status"] = "no_layout"
                return result
            choices.append(layouts)
        best = None
        for combination in product(*choices):
            _charge(stats, "joint")
            if len(combination) == 2 and combination[0][1].intersects(combination[1][1]):
                continue
            length = sum(entry[0] for entry in combination)
            if best is None or length < best[0]:
                best = (length, combination)
    except _Exhausted:
        return result
    if best is None:
        stats["status"] = "channel_conflict"
        return result
    stats.update(status="proposed", lead_mm=round(best[0], 6))
    result["channels"] = [entry[2] for entry in best[1]]
    return result
