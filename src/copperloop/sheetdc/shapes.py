"""Convert the supported, refilled KiCad 10 subset to separate copper sheets, in mm."""

import math
from collections import defaultdict
from dataclasses import dataclass, field

from shapely import LineString, Point, Polygon, box, union_all

from ..board import child, children
from ..transferlab.contract import need


@dataclass(frozen=True)
class Bore:
    xy: tuple
    drill: float
    diameter: float
    terminal: str = ""


@dataclass
class Metal:
    films: dict = field(default_factory=lambda: defaultdict(list))
    holes: list = field(default_factory=list)
    pads: dict = field(default_factory=dict)


@dataclass
class Card:
    planes: dict
    metal: dict = field(default_factory=lambda: defaultdict(Metal))


def stack(root):
    spec = child(child(root, "setup"), "stackup")
    planes = {}
    z = 0
    for layer in children(spec, "layer"):
        t = child(layer, "thickness")[1]
        need(t > 0 and math.isfinite(t), "thickness")
        name = layer[1]
        if name.endswith(".Cu"):
            need(child(layer, "type")[1] == "copper" and name not in planes, "copper")
            planes[name] = (z + t / 2, t)
        z += t
    need(
        list(planes)[0] == "F.Cu" and list(planes)[-1] == "B.Cu" and 2 <= len(planes) <= 8, "layers"
    )
    return planes


def pad_shape(item, part):
    x, y, *rotation = child(part, "at")[1:]
    angle = math.radians(-rotation[0] if rotation else 0)
    u, v, *heading = child(item, "at")[1:]
    x = round(x + math.cos(angle) * u - math.sin(angle) * v, 6)
    y = round(y + math.sin(angle) * u + math.cos(angle) * v, 6)
    w, h = child(item, "size")[1:]
    need(min(w, h) > 0 and (not heading or heading[0] % 90 == 0), "pad_rotation")
    if heading and heading[0] % 180:
        w, h = h, w
    kind = str(item[3])
    if kind == "circle":
        need(w == h, "round")
        return Point(x, y).buffer(w / 2, quad_segs=32)
    need(kind in {"roundrect", "rect"}, "pad_shape")
    r = min(w, h) * child(item, "roundrect_rratio")[1] if kind == "roundrect" else 0
    need(0 <= r < min(w, h) / 2, "corner")
    base = box(x - w / 2 + r, y - h / 2 + r, x + w / 2 - r, y + h / 2 - r)
    return base.buffer(r, quad_segs=16) if r else base


def _pad(card, metal, fp, p, ref):
    shape = pad_shape(p, fp)
    land = f"{ref}.{p[1]}"
    need(land not in metal.pads, "unique_pad")
    metal.pads[land] = shape
    if str(p[2]) == "thru_hole":
        need("*.Cu" in child(p, "layers") and len(child(p, "drill")) == 2, "hole")
        hole = child(p, "drill")[1]
        need(0 < hole < min(child(p, "size")[1:]), "drill")
        metal.holes.append(
            Bore(tuple(shape.centroid.coords[0]), hole, min(child(p, "size")[1:]), land)
        )
        layers = card.planes
    else:
        need(str(p[2]) == "smd" and "F.Cu" in child(p, "layers"), "mount")
        layers = ["F.Cu"]
    for layer in layers:
        metal.films[layer].append(shape)


def _net(item):
    name = child(item, "net")
    need(len(name) == 2 and type(name[1]) is str and name[1], "net")
    return name[1]


def read(root):
    card = Card(stack(root))
    need(not children(root, "arc"), "copper_arc")
    for item in root[1:]:
        if isinstance(item, list) and str(item[0]).startswith("gr_"):
            need(not any(str(x[1]).endswith(".Cu") for x in children(item, "layer")), "graphic")
    seen = set()
    for fp in children(root, "footprint"):
        (ref,) = [p[2] for p in children(fp, "property") if p[1] == "Reference"]
        need(child(fp, "layer")[1] == "F.Cu" and ref not in seen, "footprint")
        seen.add(ref)
        for item in fp[1:]:
            if isinstance(item, list) and str(item[0]).startswith("fp_"):
                need(
                    not any(str(x[1]).endswith(".Cu") for x in children(item, "layer")),
                    "footprint_graphic",
                )
        for p in children(fp, "pad"):
            _pad(card, card.metal[_net(p)], fp, p, ref)
    for item in children(root, "segment"):
        width = child(item, "width")[1]
        path = LineString([child(item, n)[1:] for n in ("start", "end")])
        need(width > 0 and path.length > 0, "trace")
        card.metal[_net(item)].films[child(item, "layer")[1]].append(
            path.buffer(width / 2, quad_segs=16)
        )
    for item in children(root, "via"):
        need(
            child(item, "layers")[1:] == ["F.Cu", "B.Cu"]
            and not children(item, "remove_unused_layers"),
            "through",
        )
        xy = tuple(child(item, "at")[1:])
        hole = child(item, "drill")[1]
        size = child(item, "size")[1]
        need(0 < hole < size, "via")
        metal = card.metal[_net(item)]
        metal.holes.append(Bore(xy, hole, size))
        for layer in card.planes:
            metal.films[layer].append(Point(xy).buffer(size / 2, quad_segs=32))
    for area in children(root, "zone"):
        filled = children(area, "filled_polygon")
        need(filled and not children(area, "keepout"), "no_fill")
        for part in filled:
            xy = [v[1:] for v in children(child(part, "pts"), "xy")]
            layer = child(part, "layer")[1]
            need(layer == child(area, "layer")[1], "zone_layer")
            # KiCad connects holes with duplicated zero-area bridges.
            poly = Polygon(xy)
            clean = poly.buffer(0)
            need(not clean.is_empty and abs(clean.area - poly.area) < 1e-5, "filled_polygon")
            card.metal[_net(area)].films[layer].append(clean)
    copper = defaultdict(list)
    for metal in card.metal.values():
        for layer, parts in metal.films.items():
            need(layer in card.planes, "layer")
            metal.films[layer] = union_all(parts)
            for other in copper[layer]:
                need(metal.films[layer].disjoint(other), "short")
            copper[layer].append(metal.films[layer])
    return card
