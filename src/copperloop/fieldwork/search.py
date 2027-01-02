"""Independent participant. All public board observations arrive via ask(name, args)."""

import json
import math
from collections import defaultdict
from collections.abc import Callable
from itertools import product

import numpy as np
import shapely as sh
from shapely import LineString, Point, Polygon, box, union_all
from shapely.validation import make_valid

from . import values

VIA_MM = 0.6
WIRE_MM = 0.2


class _Refusal(Exception):
    pass


def _need(ok, code):
    if not ok:
        raise _Refusal(code)


def place(origin, dx, dy):
    """Transform a local millimetre offset by a quarter turn about origin."""
    x, y, angle = origin
    u, v = {0: (dx, dy), 90: (dy, -dx), 180: (-dx, -dy), 270: (-dy, dx)}[angle]
    return [round(x + u, 6), round(y + v, 6)]


BUDGET = 131_072
_STEP = 0.25
_X0, _Y0, _X1, _Y1 = -0.655, -0.73, 5.15, 2.73  # cell envelope relative to input pad
_ORIENTATIONS = tuple(product((0, 90, 180, 270), (-1, 1)))
_LAYERS = ("F.Cu", "B.Cu")


def _charge(stats, key, amount=1):
    if stats["steps"] + amount > BUDGET:
        raise _Refusal("budget_exhausted")
    stats["steps"] += amount
    stats["work"][key] += amount


def _mask(areas):
    result = union_all(areas)
    sh.prepare(result)
    return result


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
            if (
                not back["inner"].covers(lead)
                or stub_mask.intersects(lead)
                or (not front["power"].is_empty and lead.distance(front["power"]) <= 0.3)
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
                if (
                    not back["inner"].covers(trace)
                    or avoid.intersects(trace)
                    or trace.intersection(old).length
                ):
                    continue
                if trace.difference(Point(xy).buffer(1.05)).intersects(region):
                    continue
                results.append(_option(tap, trace, region, [*xy, angle], sign, [bend]))
                if len(results) == 50:
                    return results
                break
    return results


def _layout(view, sources, stats):
    front, back, pads = view
    if back["ground"].is_empty or back["inner"].is_empty:
        return None, "no_ground_mask"
    choices = []
    for net in sources:
        taps = _taps(net, front, back, pads, stats)
        layouts = _options(net, taps, back, stats)
        if not layouts:
            return None, "no_layout"
        choices.append(layouts)
    # Stable order keeps tie-breaking deterministic. A longer second branch
    # cannot improve a pair once the current lower bound is already too high.
    best = None
    right = sorted(choices[1], key=lambda item: item[0]) if len(choices) == 2 else [None]
    for first in choices[0]:
        for second in right:
            _charge(stats, "joint")
            length = first[0] + (second[0] if second else 0)
            if best is not None and length >= best[0]:
                break
            if second and first[1].intersects(second[1]):
                continue
            best = (length, [first[2], second[2]] if second else [first[2]])
            break
    if best is None:
        return None, "channel_conflict"
    return best[1], "proposed"


def _pages(query, tool, **args):
    rows = []
    offset = 0
    total = None
    coverage = None
    while True:
        response = query(tool, offset=offset, **args)
        page = response.get("rows")
        count = response.get("total")
        mode = response.get("coverage")
        if offset == 0:
            total = count
            coverage = mode
        _need(
            type(page) is list
            and type(count) is int
            and total == count
            and type(response.get("offset")) is int
            and response["offset"] == offset
            and coverage == mode
            and "next_offset" in response,
            "bad_page",
        )
        rows.extend(page)
        nxt = response["next_offset"]
        if nxt is None:
            _need(len(rows) == total, "bad_page")
            return rows, coverage
        _need(type(nxt) is int and offset < nxt == len(rows) < total, "bad_page")
        offset = nxt


def _decode(features):
    chunks = {}
    for item in features:
        kind = item["shape"]
        if kind == "line":
            yield item, LineString(item["points"]).buffer(item["width"] / 2)
        elif kind == "rect":
            yield item, box(*item["bounds"])
        elif kind == "disc":
            yield item, Point(item["at"]).buffer(item["diameter"] / 2)
        elif kind == "rings":
            original, rings = chunks.setdefault(item["id"], (item, {}))
            _need(all(original[k] == item[k] for k in ("kind", "port", "layer")), "bad_ring")
            key = item["ring"]
            _need(type(key) is int and 0 <= key <= len(rings), "bad_ring")
            ring = rings.setdefault(key, [])
            _need(type(item["start"]) is int and len(ring) == item["start"], "bad_ring")
            pairs = item["nm_delta"].split()
            _need(1 <= len(pairs) <= 192, "bad_ring")
            x = y = 0
            for pair in pairs:
                dx, dy = map(int, pair.split(","))
                x += dx
                y += dy
                _need(abs(x) <= 300_000_000 and abs(y) <= 300_000_000, "bad_ring")
                ring.append([x / 1e6, y / 1e6])
        else:
            raise _Refusal("unsupported_geometry")
    for obj, rings in chunks.values():
        _need(all(len(r) >= 4 and r[0] == r[-1] for r in rings.values()), "bad_ring")
        poly = Polygon(rings[0], [rings[k] for k in range(1, len(rings))])
        yield obj, make_valid(poly) if not poly.is_valid else poly


def _reconstruct(anchors, features, coverage):
    sides = {k: dict(fixed=[], tracks=[], thru=[], power=[]) for k in ("F.Cu", "B.Cu")}
    back = sides["B.Cu"]
    pads = defaultdict(list)
    for i, port in enumerate(anchors):
        net = f"p{i}"
        for row in port:
            if row["kind"] == "wire":
                sides[row["layer"]]["tracks"].append((net, LineString(row["points"])))
            elif row["kind"] == "resistor_pad":
                pads[net].append(tuple(row["at"]))
            elif row["kind"] == "through":
                back["thru"].append((net, tuple(row["at"])))
    outlines = []
    surface = []
    ground = []
    for row, geom in _decode(features):
        kind = row["kind"]
        _need(
            row["layer"] in (*_LAYERS, "*")
            and kind
            in {
                "outline",
                "print",
                "court",
                "ground",
                "plane",
                "wire",
                "pad",
                "via",
                "graphic",
                "keepout",
            },
            "unsupported_geometry",
        )
        _need(coverage != "outline_only" or kind == "outline", "mixed_coverage")
        if kind == "outline":
            outlines.append(geom)
        elif kind in ("print", "court"):
            surface.append(geom)
        elif kind == "ground":
            if row["layer"] == "B.Cu":
                ground.append(geom)
        elif kind == "plane":
            sides[row["layer"]]["power"].append(geom)
        else:
            net = None if row["port"] is None else f"p{row['port']}"
            for layer, side in sides.items():
                if row["layer"] in (layer, "*"):
                    side["fixed"].append((kind, net, geom))
    # Never route beyond the observed window. The ablation alone assumes an
    # empty board with a ground return inside that window. It cannot certify it.
    back["inner"] = _mask(outlines).buffer(-0.500005)
    if coverage == "outline_only":
        ground = [back["inner"]]
    back["ground"] = _mask(ground)
    back["blocked"] = _mask(surface + [geom.buffer(0.200005) for _, _, geom in back["fixed"]])
    for side in sides.values():
        side["power"] = _mask(side["power"])
    return sides["F.Cu"], back, pads


MAX_QUERIES = 32
MAX_BYTES = 32 * 1024


def _plan(query, stats):
    brief = query("brief")
    _need(brief.get("profile") == "v45" and brief.get("fixture") in ("cc", "pull"), "invalid_brief")
    kind = brief["fixture"]
    count = brief.get("ports")
    maximum = brief.get("max_radius")
    _need(
        type(count) is int
        and count == (2 if kind == "cc" else 1)
        and type(maximum) in (int, float)
        and 0 < maximum <= 14,
        "invalid_brief",
    )
    try:
        parts, stats["pairs"] = values.choose(kind, brief["requirements"], brief["grid"])
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise _Refusal("invalid_brief") from None
    _need(parts is not None, "no_values")
    ports = [_pages(query, "anchors", port=i)[0] for i in range(count)]
    _need(all(ports), "no_anchors")
    points = []
    for port in ports:
        for row in port:
            _need(
                type(row) is dict and row.get("kind") in ("wire", "resistor_pad", "through"),
                "bad_anchor",
            )
            xy = row.get("points") if row["kind"] == "wire" else [row.get("at")]
            _need(
                type(xy) is list
                and len(xy) == (2 if row["kind"] == "wire" else 1)
                and all(
                    type(p) is list
                    and len(p) == 2
                    and all(type(z) in (int, float) and 0 < z <= 250 for z in p)
                    for p in xy
                ),
                "bad_anchor",
            )
            points.extend(xy)
    # Start around observed signal contacts. Widen once on failure. Both
    # windows share the same query budget and placement search counters.
    x, y = zip(*points, strict=True)
    radius = min(maximum, max(max(x) - min(x), max(y) - min(y)) / 2 + 8.5)
    sources = [f"p{i}" for i in range(count)]
    for size in dict.fromkeys((radius, maximum)):
        records, mode = _pages(
            query, "window", x=(min(x) + max(x)) / 2, y=(min(y) + max(y)) / 2, radius=size
        )
        _need(
            mode in ("features", "outline_only") and stats["coverage"] in (None, mode),
            "mixed_coverage",
        )
        stats["coverage"] = mode
        try:
            view = _reconstruct(ports, records, mode)
        except (
            KeyError,
            IndexError,
            AttributeError,
            TypeError,
            ValueError,
            ArithmeticError,
            sh.errors.GEOSException,
        ):
            raise _Refusal("bad_geometry") from None
        channels, stats["status"] = _layout(view, sources, stats)
        if channels:
            stats["channels"] = [c | parts for c in channels]
            return


def solve(ask: Callable[[str, dict], dict]) -> dict:
    """Plan one proposal. Caller exceptions propagate so runner faults stay distinguishable."""
    result = dict(
        channels=None,
        status="no_layout",
        coverage=None,
        queries=0,
        calls=dict.fromkeys(("brief", "anchors", "window"), 0),
        pairs=0,
        steps=0,
        work=dict.fromkeys(("taps", "straight", "grid", "bent", "joint"), 0),
    )

    def query(tool, **args):
        _need(result["queries"] < MAX_QUERIES, "query_budget")
        result["queries"] += 1
        result["calls"][tool] += 1
        reply = ask(tool, args)
        try:
            size = len(json.dumps(reply, ensure_ascii=True, separators=(",", ":"), allow_nan=False))
        except (TypeError, ValueError, RecursionError, OverflowError):
            raise _Refusal("bad_response") from None
        _need(type(reply) is dict and size <= MAX_BYTES, "bad_response")
        return reply

    try:
        _plan(query, result)
    except _Refusal as error:
        result["status"] = str(error)
    return result
