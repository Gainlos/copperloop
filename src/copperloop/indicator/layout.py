"""Conservative planar footprint screen and a deliberately limited three-run router."""

import math
from dataclasses import dataclass
from itertools import product

from shapely import LineString, MultiPoint, Point, STRtree, box
from shapely.ops import polygonize

from ..board import child, children, read_board
from .spec import WIDTH, D, R, ends


@dataclass
class Scene:
    area: object
    bodies: STRtree
    copper: STRtree
    names: list
    pins: dict


def rectangle(place):
    x, y, d = place
    w, h = (1.8, 1.0) if d in ("E", "W") else (1.0, 1.8)
    return box(x - w, y - h, x + w, y + h)


def _transform(fp):
    x, y, *rotation = child(fp, "at")[1:]
    angle = math.radians(-rotation[0] if rotation else 0)
    c, s = math.cos(angle), math.sin(angle)

    def absolute(node):
        a, b = node[1:3]
        return round(x + a * c - b * s, 6), round(y + a * s + b * c, 6)

    return absolute


def _segment(obj):
    return LineString([child(obj, "start")[1:3], child(obj, "end")[1:3]])


def _net(node):
    return child(node, "net")[-1] if children(node, "net") else ""


def scene(board):
    root = read_board(board)
    outlines = [
        _segment(g) for g in children(root, "gr_line") if child(g, "layer")[1] == "Edge.Cuts"
    ]
    areas = list(polygonize(outlines))
    if not areas:
        raise ValueError("No supported board outline")
    area = max(areas, key=lambda p: p.area).buffer(-0.6)
    bodies = []
    blocks = []
    names = []
    pins = {}
    for fp in children(root, "footprint"):
        absolute = _transform(fp)
        ref = next(p[2] for p in children(fp, "property") if p[1] == "Reference")
        hull = []
        for p in children(fp, "pad"):
            layers = child(p, "layers")[1:]
            if not ("F.Cu" in layers or "*.Cu" in layers):
                continue
            center = absolute(child(p, "at"))
            radius = math.hypot(*child(p, "size")[1:]) / 2
            if str(p[3]) == "circle":
                radius = child(p, "size")[1] / 2
            disc = Point(center).buffer(radius)
            blocks.append(disc)
            names.append(_net(p))
            hull.extend(disc.exterior.coords[::8])
            if p[1] and _net(p):
                pins[ref, p[1]] = (center, _net(p))
        if child(fp, "layer")[1] == "F.Cu":
            for tag in ("fp_line", "fp_rect", "fp_arc", "fp_circle"):
                for art in children(fp, tag):
                    if child(art, "layer")[1] not in ("F.CrtYd", "F.Fab", "F.SilkS"):
                        continue
                    for key in ("start", "end", "center", "mid"):
                        if children(art, key):
                            hull.append(absolute(child(art, key)))
            if hull:
                bodies.append(MultiPoint(hull).envelope)
    for v in children(root, "via"):
        blocks.append(Point(child(v, "at")[1:3]).buffer(child(v, "size")[1] / 2))
        names.append(_net(v))
    for t in children(root, "segment"):
        if child(t, "layer")[1] == "F.Cu":
            blocks.append(_segment(t).buffer(child(t, "width")[1] / 2))
            names.append(_net(t))
    return Scene(area, STRtree(bodies), STRtree(blocks), names, pins)


def occupied(snapshot, loc):
    rect = rectangle(loc)
    return bool(
        not snapshot.area.covers(rect)
        or snapshot.bodies.query(rect, predicate="dwithin", distance=0.1).size
    )


def _free(s, shape, clearance, rail=None):
    indices = s.copper.query(shape, predicate="dwithin", distance=clearance)
    return all(s.names[i] == rail for i in indices)


def _proposal(power, ground, coord, axis, sign):
    # Both components face away from their anchor pads, with a common far row.
    a, b = power[axis], ground[axis]

    def point(p, q):
        return [p, q] if axis == 0 else [q, p]

    heading = ("S", "N") if axis == 0 else ("E", "W")
    first = heading[0 if sign == 1 else 1]
    second = heading[1 if sign == 1 else 0]
    r = point(a, coord) + [first]
    d = point(b, coord) + [second]
    (rp, rm), (dm, dg) = ends(r), ends(d)
    return dict(
        place={R: r, D: d},
        paths=[[list(power), list(rp)], [list(rm), list(dm)], [list(dg), list(ground)]],
    )


def search(snapshot, rail, limit=2):
    s = snapshot
    options = []
    power = [v[0] for v in s.pins.values() if v[1] == rail]
    ground = [v[0] for v in s.pins.values() if v[1] == "GND"]
    for a, b in product(power, ground):
        if math.dist(a, b) > 30:
            continue
        for axis in (0, 1):
            dx = abs(a[axis] - b[axis])
            if dx < 2.2:
                continue
            u = 1 - axis
            for sign in (-1, 1):
                outer = max(a[u] * sign, b[u] * sign)
                for offset in (3, 4, 5, 6, 7, 8, 9, 10, 12, 15):
                    coord = round((outer + offset) * sign, 5)
                    cost = round(dx + abs(a[u] - b[u]) + 2 * (offset - 1), 6)
                    if cost <= 42:
                        options.append((cost, a, b, coord, axis, sign))
    options.sort()
    results = []
    seen = set()
    for n, (_, a, b, coord, axis, sign) in enumerate(options, 1):
        proposal = _proposal(a, b, coord, axis, sign)
        loc = proposal["place"]
        key = tuple(loc[R])
        if key in seen or any(occupied(s, p) for p in loc.values()):
            continue
        if not all(_free(s, Point(pt), 1.26) for location in loc.values() for pt in ends(location)):
            continue
        if not all(
            s.area.covers(LineString(path)) and _free(s, LineString(path), WIDTH / 2 + 0.31, net)
            for path, net in zip(proposal["paths"], (rail, None, "GND"), strict=True)
        ):
            continue
        seen.add(key)
        results.append(dict(proposal=proposal, examined=n))
        if len(results) == limit:
            break
    return results, len(options)
