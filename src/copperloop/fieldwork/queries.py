"""Read-only extraction for three development inputs. No solver/grade dispatch."""

import json
import math
from collections import defaultdict

from sexpdata import loads
from shapely import LineString, MultiPoint, Point, box, union_all

from ..board import child, children, polygon
from ..transferlab.board import place
from ..transferlab.contract import GRID, JOBS, need

MAX_BYTES = 32 * 1024
MAX_RADIUS = 14
MAX_QUERIES = 32
LAYERS = ("F.Cu", "B.Cu")
# Explicit public work order parameters. Resistances in kΩ, times in ns.
FIXTURES = {
    "cc": dict(
        old_k=5.1,
        drivers_k=[10, 22, 56],
        loads_k=[2000, 10000],
        port_pf=[10, 50],
        high=[0.66, 0.85],
        swing=0.05,
        normal=0.01,
        short=0.03,
        deadline_ns=60000,
    ),
    "pull": dict(
        old_k=10,
        drivers_k=[0.020, 0.080],
        loads_k=[1000, 4700],
        port_pf=[10, 40],
        high=[0.50, 0.72],
        swing=0.45,
        normal=0.025,
        short=0.05,
        deadline_ns=25000,
    ),
}


def _schema(**properties):
    return dict(
        type="object", properties=properties, required=list(properties), additionalProperties=False
    )


_OFFSET = dict(type="integer", minimum=0)
_MM = dict(type="number", exclusiveMinimum=0, maximum=250)
SCHEMAS = {
    "brief": _schema(),
    "anchors": _schema(port=dict(type="integer", minimum=0, maximum=1), offset=_OFFSET),
    "window": _schema(
        x=_MM,
        y=_MM,
        radius=dict(type="number", exclusiveMinimum=0, maximum=MAX_RADIUS),
        offset=_OFFSET,
    ),
}
DESCRIPTIONS = {
    "brief": "Read public monitor limits, units, resistor grid and number of input ports.",
    "anchors": "Page through original wires, resistor pads and through contacts for one zero-based port. Start at offset 0.",
    "window": "Read approximate geometry in a square of radius up to 14 mm. Start at offset 0 and follow next_offset. This does not certify clearances.",
}


def _encode(data):
    return json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def _size(data):
    # Bound both a compact structured result and an escaped, indented text
    # representation. Leave 2 KiB spare for the integration layer.
    return len(_encode(data)) + len(_encode(json.dumps(data, indent=2)))


def _page(rows, offset, limit, **meta):
    if type(offset) is not int or not 0 <= offset <= len(rows):
        raise ValueError("offset")

    def pack(end):
        return dict(
            **meta,
            rows=rows[offset:end],
            offset=offset,
            total=len(rows),
            next_offset=end if end < len(rows) else None,
        )

    # Count both the text representation and structured JSON. Leave a small
    # reserve for envelope extensions, and never split a feature row in two.
    low = offset
    high = min(offset + limit, len(rows))
    while low < high:
        # Bound the work of encoding hypothetical pages.
        mid = (low + high + 1) // 2
        if _size(pack(mid)) <= MAX_BYTES - 2048:
            low = mid
        else:
            high = mid - 1
    if low == offset < len(rows):
        raise ValueError("unpageable")
    return pack(low)


def _ring_delta(points):
    result = []
    x = y = 0
    for a, b in points:
        result.append(f"{a - x},{b - y}")
        x, y = a, b
    return " ".join(result)


# Geometry-only subset of the v45 reader. No placement masks, ranked
# points, electrical screening or solver state are produced on the host.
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


def _collect(pcb, ports, blocked):
    # Same limited shape coverage as the public v45 participant.
    board = loads(pcb.decode())
    need(isinstance(board, list) and board and str(board[0]) == "kicad_pcb", "unsupported_board")
    if {r[1] for r in child(board, "layers")[1:] if r[1].endswith(".Cu")} != set(
        LAYERS
    ) or children(board, "arc"):
        raise ValueError("unsupported_board")
    rows = []
    endpoints = defaultdict(list)

    def add(layer, kind, net, geom, shape="rings", **params):
        port = ports.index(net) if net in ports else None
        rows.append((geom, dict(layer=layer, kind=kind, port=port, shape=shape, **params)))
        if port is not None:
            if kind == "wire":
                endpoints[port].append(dict(kind="wire", layer=layer, points=params["points"]))
            elif layer == "*" and kind in ("pad", "via"):
                endpoints[port].append(dict(kind="through", layer=layer, at=params["at"]))

    add("*", "outline", None, _outline(board))
    for fp in children(board, "footprint"):
        at = child(fp, "at")[1:]
        if len(at) > 2 and at[2] % 90:
            raise ValueError("unsupported_rotation")
        origin = [*at[:2], at[2] % 360 if len(at) > 2 else 0]
        for pad in children(fp, "pad"):
            xy = _position(origin, pad)
            size = child(pad, "size")[1:]
            copper = child(pad, "layers")[1:]
            net = _value(pad, "net")
            if net in ports and "F.Cu" in copper and fp[1].startswith("Resistor_SMD:"):
                endpoints[ports.index(net)].append(dict(kind="resistor_pad", layer="F.Cu", at=xy))
            for layer in ["*"] if "*.Cu" in copper else [k for k in LAYERS if k in copper]:
                if str(pad[3]) == "circle":
                    add(
                        layer,
                        "pad",
                        net,
                        Point(xy).buffer(size[0] / 2),
                        "disc",
                        at=xy,
                        diameter=size[0],
                    )
                else:
                    geom = _box(xy, size, child(pad, "at")[1:])
                    add(layer, "pad", net, geom, "rect", at=xy, bounds=geom.bounds)
        courts = []
        for obj in fp[2:]:
            layer = _value(obj, "layer")
            if layer in LAYERS and str(obj[0]).startswith("fp_"):
                add(layer, "graphic", None, _graphic(origin, obj))
            if layer == "B.CrtYd" or (layer == "F.CrtYd" and fp[1].startswith("MountingHole:")):
                courts.append(_graphic(origin, obj))
            if layer == "B.SilkS" and not children(obj, "hide"):
                add("B.Cu", "print", None, _graphic(origin, obj))
        if courts:
            add("B.Cu", "court", None, union_all(courts).envelope)
        for zone in children(fp, "zone"):
            if children(zone, "keepout"):
                add("*", "keepout", None, polygon(child(zone, "polygon")))
    for row in children(board, "gr_text"):
        if _value(row, "layer") == "B.SilkS":
            add("B.Cu", "print", None, _graphic((0, 0, 0), row))
    for row in children(board, "segment"):
        points = [child(row, k)[1:] for k in ("start", "end")]
        width = _value(row, "width")
        line = LineString(points)
        add(
            _value(row, "layer"),
            "wire",
            _value(row, "net"),
            line.buffer(width / 2),
            "line",
            points=points,
            width=width,
        )
    for row in children(board, "via"):
        center = child(row, "at")[1:3]
        size = _value(row, "size")
        add(
            "*",
            "via",
            _value(row, "net"),
            Point(center).buffer(size / 2),
            "disc",
            at=center,
            diameter=size,
        )
    for zone in children(board, "zone"):
        if children(zone, "keepout"):
            add("*", "keepout", None, polygon(child(zone, "polygon")))
            continue
        fill = union_all([polygon(r) for r in children(zone, "filled_polygon")])
        add(
            _value(zone, "layer"), "ground" if _value(zone, "net") == "GND" else "plane", None, fill
        )
    if blocked is not None:
        add("*", "keepout", None, box(*blocked), "rect", bounds=blocked)
    return rows, endpoints


def _polys(geom):
    if geom.geom_type == "Polygon" and not geom.is_empty:
        yield geom
    elif hasattr(geom, "geoms"):
        for child_geom in geom.geoms:
            yield from _polys(child_geom)


def _region(features, bounds, masked):
    rows = []
    n = 0
    for geom, feature in features:
        if masked and feature["kind"] != "outline":
            continue
        if not geom.intersects(bounds):
            continue
        if feature["shape"] != "rings":
            rows.append(feature)
            continue
        for part in _polys(geom.intersection(bounds)):
            # Exterior followed by holes, nm integers. Large rings span pages.
            n += 1
            for ring_id, ring in enumerate([part.exterior, *part.interiors]):
                pts = [[round(x * 1e6), round(y * 1e6)] for x, y in ring.coords]
                for start in range(0, len(pts), 192):
                    rows.append(
                        dict(
                            **feature,
                            id=n,
                            ring=ring_id,
                            start=start,
                            nm_delta=_ring_delta(pts[start : start + 192]),
                        )
                    )
    return rows


def _mm(value):
    return type(value) in (int, float) and 0 < value <= 250 and math.isfinite(value)


class Service:
    """One pre-admitted source and work order per instance. Never read files here."""

    def __init__(self, job: str, pcb: bytes, *, masked=False, keepout=None):
        need(type(job) is str and job in JOBS, "unknown_job")
        need(type(pcb) is bytes and type(masked) is bool, "invalid_source")
        if keepout is not None:
            need(
                type(keepout) in (tuple, list)
                and len(keepout) == 4
                and all(map(_mm, keepout))
                and keepout[0] < keepout[2]
                and keepout[1] < keepout[3],
                "invalid_keepout",
            )
            keepout = tuple(keepout)
        self._kind = job.split("-")[1]
        self._ports = len(JOBS[job])
        self._features, self._endpoints = _collect(pcb, JOBS[job], keepout)
        self._masked = masked
        self._window = None
        self._rows = []
        self._calls = 0

    @property
    def calls(self) -> int:
        return self._calls

    def ask(self, name: str, args: dict) -> dict:
        """Charge every attempt. Only contact metadata and local geometry can be read."""
        need(self._calls < MAX_QUERIES, "query_budget")
        self._calls += 1
        need(type(name) is str and name in SCHEMAS, "unknown_query")
        need(
            type(args) is dict
            and all(type(key) is str for key in args)
            and args.keys() == SCHEMAS[name]["properties"].keys(),
            "query_fields",
        )
        if name == "brief":
            response = dict(
                fixture=self._kind,
                ports=self._ports,
                grid=GRID,
                requirements=FIXTURES[self._kind],
                units="mm, kOhm, pF, ns",
                profile="v45",
                max_radius=MAX_RADIUS,
                max_calls=MAX_QUERIES,
            )
        elif name == "anchors":
            index = args["port"]
            need(type(index) is int and 0 <= index < self._ports, "port")
            response = _page(self._endpoints[index], args["offset"], 8)
        else:
            key = tuple(args[k] for k in ("x", "y", "radius"))
            need(all(map(_mm, key)) and key[2] <= MAX_RADIUS, "window")
            if key != self._window:
                x, y, r = key
                self._rows = _region(self._features, box(x - r, y - r, x + r, y + r), self._masked)
                self._window = key
            response = _page(
                self._rows,
                args["offset"],
                256,
                coverage="outline_only" if self._masked else "features",
            )
        need(_size(response) <= MAX_BYTES - 2048, "page_size")
        # Return only immutable-by-copy JSON data. Callers cannot poison a cached page.
        return json.loads(_encode(response))
