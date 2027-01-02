"""Read-only SNS07 geometry queries. No proposals, connectivity grades or route ranking."""

from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
from math import dist

from sexpdata import loads
from shapely import Point, union_all

from ..board import child, children, polygon
from ..extension.footprints import BOARD_SHA256

_TARGETS = ("/LED_PWM", "GND")
_MAX_BYTES = 512 * 1024
_MAX_RADIUS = 15
_MAX_OFFSET = 4096
_MAX_LIMIT = 64


def _value(row, name):
    items = children(row, name)
    return items[0][1] if items else None


def _bounds(points, margin=0):
    xs, ys = zip(*points, strict=True)
    return [
        round(n, 8)
        for n in (min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin)
    ]


def _position(origin, xy):
    """KiCad front placement, positive angles turn counterclockwise in screen axes."""
    ox, oy, *turn = origin
    x, y = xy[:2]
    dx, dy = {0: (x, y), 90: (y, -x), 180: (-x, -y), 270: (-y, x)}[(turn or [0])[0] % 360]
    return [round(ox + dx, 6), round(oy + dy, 6)]


def _box(xy, size, at):
    x, y = xy
    w, h = size
    # Pad and property orientations on a PCB already include the footprint turn.
    if len(at) > 2 and at[2] % 180:
        w, h = h, w
    return _bounds([(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)])


def _ink(text, obj, origin):
    """Approximate centred single-line text. Never expose board annotations."""
    font = child(child(obj, "effects"), "font")
    w, h = child(font, "size")[1:]
    at = child(obj, "at")[1:]
    return _box(_position(origin, at), [w * (len(text) + 1) * 1.2, h * 1.6], at)


def _graphic(obj, origin):
    def point(name):
        return _position(origin, child(obj, name)[1:])

    stroke = child(child(obj, "stroke"), "width")[1] / 2
    if str(obj[0]) == "fp_circle":
        center = point("center")
        return _bounds([center], dist(center, point("end")) + stroke)
    if str(obj[0]) == "fp_poly":
        points = [_position(origin, xy[1:]) for xy in children(child(obj, "pts"), "xy")]
    else:
        points = [point("start"), point("end")]
    return _bounds(points, stroke)


def _footprint(fp):
    pos = child(fp, "at")[1:]
    properties = children(fp, "property")
    (ref,) = [p[2] for p in properties if p[1] == "Reference"]
    for pad in children(fp, "pad"):
        at = child(pad, "at")[1:]
        xy = _position(pos, at)
        size = child(pad, "size")[1:]
        layers = child(pad, "layers")[1:]
        copper = ["F.Cu", "B.Cu"] if "*.Cu" in layers else [s for s in layers if s.endswith(".Cu")]
        kind = "hole" if str(pad[2]) == "np_thru_hole" else "pad" if copper else "aperture"
        yield dict(
            kind=kind,
            ref=ref,
            pad=pad[1],
            net=_value(pad, "net"),
            layers=copper or layers,
            xy_mm=xy,
            bounds_mm=_box(xy, size, at),
            shape=str(pad[3]),
            mount=str(pad[2]),
            drill_mm=_value(pad, "drill"),
        )
    # Court outlines can be composed of many lines. Include their interiors.
    courts = []
    for element in fp[2:]:
        layer = _value(element, "layer")
        if layer == "F.CrtYd":
            rect = _graphic(element, pos)
            courts.extend([rect[:2], rect[2:]])
        if layer == "F.SilkS" and not children(element, "hide"):
            if str(element[0]) == "property":
                bounds = _ink(element[2], element, pos)
                kind = "silk_text"
            else:
                bounds = _graphic(element, pos)
                kind = "silk"
            yield dict(kind=kind, ref=ref, layers=[layer], bounds_mm=bounds)
    if courts:
        yield dict(kind="courtyard", ref=ref, layers=["F.CrtYd"], bounds_mm=_bounds(courts))


def _board_objects(board):
    for fp in children(board, "footprint"):
        yield from _footprint(fp)
    for via in children(board, "via"):
        xy = child(via, "at")[1:3]
        size = child(via, "size")[1]
        yield dict(
            kind="via",
            net=_value(via, "net"),
            xy_mm=xy,
            layers=child(via, "layers")[1:],
            bounds_mm=_bounds([xy], size / 2),
            diameter_mm=size,
            drill_mm=_value(via, "drill"),
        )
    for row in [*children(board, "segment"), *children(board, "gr_line")]:
        layer = _value(row, "layer")
        a, b = (child(row, n)[1:] for n in ("start", "end"))
        if str(row[0]) == "segment":
            width = child(row, "width")[1]
            yield dict(
                kind="track",
                net=_value(row, "net"),
                layers=[layer],
                start_mm=a,
                end_mm=b,
                width_mm=width,
                bounds_mm=_bounds([a, b], width / 2),
            )
        elif layer == "Edge.Cuts":
            yield dict(kind="edge", layers=[layer], start_mm=a, end_mm=b, bounds_mm=_bounds([a, b]))
        elif layer.endswith(".SilkS"):
            yield dict(kind="silk", layers=[layer], bounds_mm=_graphic(row, [0, 0]))
    for text in children(board, "gr_text"):
        layer = _value(text, "layer")
        if layer.endswith(".SilkS"):
            yield dict(kind="silk_text", layers=[layer], bounds_mm=_ink(text[1], text, [0, 0]))
    for zone in children(board, "zone"):
        points = children(child(child(zone, "polygon"), "pts"), "xy")
        common = dict(layers=[child(zone, "layer")[1]], bounds_mm=_bounds([p[1:] for p in points]))
        if children(zone, "keepout"):
            banned = [str(x[0]) for x in child(zone, "keepout")[1:] if str(x[1]) == "not_allowed"]
            yield dict(kind="keepout", prohibited=banned, **common)
        else:
            # Only an intersection test at the queried point is made public.
            fill = union_all([polygon(row) for row in children(zone, "filled_polygon")])
            yield dict(kind="zone_outline", net=_value(zone, "net"), _fill=fill, **common)


@lru_cache(maxsize=1)
def _index(pcb):
    items = list(_board_objects(loads(pcb.decode())))
    extents = _bounds(
        [p for row in items if row["kind"] == "edge" for p in (row["start_mm"], row["end_mm"])]
    )
    return items, extents


def _read(pcb):
    if type(pcb) is not bytes or len(pcb) > _MAX_BYTES or sha256(pcb).hexdigest() != BOARD_SHA256:
        raise ValueError("unexpected_survey_source")
    items, bounds = _index(pcb)
    return items, dict(
        board_sha256=BOARD_SHA256, units="mm", board_bounds_mm=bounds.copy(), drc_checked=False
    )


def anchors(pcb: bytes) -> dict:
    """Original pads, vias and distinct trace endpoints on the two accessible nets."""
    objects, result = _read(pcb)
    occupied = set()
    endpoints = set()
    items = []
    for row in objects:
        net = row.get("net")
        if net not in _TARGETS:
            continue
        if row["kind"] in ("pad", "via"):
            keys = ("kind", "net", "xy_mm", "layers", "ref", "pad")
            items.append({k: deepcopy(row[k]) for k in keys if k in row})
            occupied.update((net, tuple(row["xy_mm"]), layer) for layer in row["layers"])
        elif row["kind"] == "track":
            endpoints.update((net, tuple(row[k]), row["layers"][0]) for k in ("start_mm", "end_mm"))
    for net, xy, layer in endpoints - occupied:
        items.append(dict(kind="endpoint", net=net, xy_mm=list(xy), layers=[layer]))
    items.sort(key=lambda item: (item["net"], item["xy_mm"], item["layers"], item["kind"]))
    return dict(
        **result,
        total=len(items),
        items=items,
        limitations=[
            "source geometry only",
            "no route access or clearance guarantee",
            "interior track points and pour interiors omitted",
        ],
    )


def _intersects(a, b):
    return a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]


def window(pcb: bytes, x, y, radius, offset=0, limit=32) -> dict:
    """Page source objects intersecting the closed millimetre square x±radius, y±radius."""
    if (
        type(offset) is not int
        or type(limit) is not int
        or not (0 <= offset <= _MAX_OFFSET and 1 <= limit <= _MAX_LIMIT)
    ):
        raise ValueError("invalid_survey_page")
    if any(type(v) not in (int, float) for v in (x, y, radius)) or not 0 < radius <= _MAX_RADIUS:
        raise ValueError("invalid_survey_window")
    objects, result = _read(pcb)
    x0, y0, x1, y1 = result["board_bounds_mm"]
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        raise ValueError("invalid_survey_center")
    square = [round(v, 8) for v in (x - radius, y - radius, x + radius, y + radius)]
    hits = [row for row in objects if _intersects(square, row["bounds_mm"])]
    items = []
    for row in hits[offset : offset + limit]:
        item = deepcopy({k: v for k, v in row.items() if k != "_fill"})
        if "_fill" in row:
            item["source_fill_at_center"] = bool(row["_fill"].covers(Point(x, y)))
        items.append(item)
    end = offset + len(items)
    return dict(
        **result,
        window_mm=square,
        total=len(hits),
        offset=offset,
        limit=limit,
        next_offset=end if end < len(hits) else None,
        items=items,
        limitations=[
            "conservative closed bounding boxes without clearance margins",
            "estimated silk text",
            "zone outlines with centre sample from stored fill",
            "fabrication graphics and 3D bodies omitted",
            "native checks required",
        ],
    )
