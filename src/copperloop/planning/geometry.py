"""Read-only geometry queries on KiCad 10 normalized boards. Coordinates in mm."""

from cmath import phase, rect
from math import ceil, dist, isfinite, radians, tau

from shapely import LineString, Point, box, polygonize_full, union_all
from shapely.affinity import rotate

from ..board import child, children
from ..real.edit import describe

SIDES = ("F.Cu", "B.Cu")
EDGE_MARGIN = 0.5


def arc_points(start, mid, end):
    # Reconstruct the circumcenter and follow the sweep through the KiCad midpoint.
    a, b, c = (complex(*xy) for xy in (start, mid, end))
    u, v = b - a, c - a
    det = 2 * (u.conjugate() * v).imag
    if abs(det) < 1e-10:
        raise ValueError("Degenerate outline arc")
    center = a + 1j * (abs(v) ** 2 * u - abs(u) ** 2 * v) / det
    sweep = phase((c - center) / (a - center)) % tau
    if phase((b - center) / (a - center)) % tau > sweep:
        sweep -= tau
    # Chord error below 0.001 mm for the frozen boards.
    count = max(2, ceil(abs(sweep) * (abs(a - center) / 0.008) ** 0.5))
    for i in range(1, count):
        point = center + (a - center) * rect(1, sweep * i / count)
        yield point.real, point.imag


def perimeter(root):
    edges = []
    for item in root[1:]:
        if not children(item, "layer") or child(item, "layer")[1] != "Edge.Cuts":
            continue
        if str(item[0]) == "gr_rect":
            a, b = (child(item, k)[1:] for k in ("start", "end"))
            shape = box(*a, *b)
            if not shape.is_valid or not shape.area:
                raise ValueError("Degenerate outline rectangle")
            edges.append(shape.exterior)
            continue
        if str(item[0]) not in ("gr_line", "gr_arc"):
            raise ValueError("Unsupported Edge.Cuts geometry")
        # Adjacent endpoints in the keyboard file can differ by one nanometre.
        a, b = (tuple(round(v, 5) for v in child(item, k)[1:]) for k in ("start", "end"))
        curve = arc_points(a, child(item, "mid")[1:], b) if str(item[0]) == "gr_arc" else ()
        edges.append(LineString([a, *curve, b]))
    rings, cuts, dangles, invalid = polygonize_full(edges)
    if len(rings.geoms) != 1 or not all(g.is_empty for g in (cuts, dangles, invalid)):
        raise ValueError("Expected one closed board perimeter")
    return rings.geoms[0]


def net(item):
    return child(item, "net")[1] if children(item, "net") else ""


def pads(fp):
    """Conservative pad envelopes. Pad orientations are absolute in saved KiCad files."""
    origin = child(fp, "at")[1:]
    rotation = rect(1, -radians(origin[2] if len(origin) > 2 else 0))
    for pad in children(fp, "pad"):
        at = child(pad, "at")[1:]
        center = complex(*origin[:2]) + complex(*at[:2]) * rotation
        x, y = center.real, center.imag
        w, h = child(pad, "size")[1:]
        if str(pad[3]) == "circle":
            geom = Point(x, y).buffer(w / 2)
        else:
            geom = box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            geom = rotate(geom, -at[2] if len(at) > 2 else 0, origin=(x, y))
        names = child(pad, "layers")[1:]
        sides = [s for s in SIDES if s in names or "*.Cu" in names]
        yield pad, (round(x, 6), round(y, 6)), geom, sides


class Layout:
    """Queries return bounded observations. No candidate, target or verifier labels."""

    def __init__(self, root):
        self.outline = perimeter(root)
        self.info = describe(root)
        self.info.update(
            bounds_mm=self.outline.bounds,
            copper_layers=[e[1] for e in child(root, "layers")[1:] if e[1].endswith(".Cu")],
            edge_margin_mm=EDGE_MARGIN,
        )
        self.components = {}
        self.vias = []
        self.objects = {side: [] for side in SIDES}
        for fp in children(root, "footprint"):
            ref = next((p[2] for p in children(fp, "property") if p[1] == "Reference"), None)
            entries = []
            for pad, xy, geom, sides in pads(fp):
                entries.append({"number": pad[1], "at": xy, "net": net(pad), "sides": sides})
                for side in sides:
                    self.objects[side].append(("pad", net(pad), geom))
            if ref:
                self.components.setdefault(ref, []).append(
                    {"at": child(fp, "at")[1:3], "pads": entries}
                )
        for via in children(root, "via"):
            if child(via, "layers")[1:] != list(SIDES):
                raise ValueError("Only through vias supported for spatial queries")
            at = tuple(child(via, "at")[1:3])
            diameter = child(via, "size")[1]
            self.vias.append({"net": net(via), "at": at, "diameter_mm": diameter})
            for side in SIDES:
                self.objects[side].append(("via", net(via), Point(*at).buffer(diameter / 2)))
        for segment in children(root, "segment"):
            side = child(segment, "layer")[1]
            if side in SIDES:
                line = LineString([child(segment, k)[1:] for k in ("start", "end")])
                self.objects[side].append(
                    ("track", net(segment), line.buffer(child(segment, "width")[1] / 2))
                )
        self.info["nets"] = sorted(
            {name for objs in self.objects.values() for _, name, _ in objs if name}
            | {z["net"] for z in self.info["zones"]}
        )

    def locate(self, reference):
        found = self.components.get(reference, [])
        if len(found) != 1:
            raise ValueError(f"Expected a unique component reference {reference}")
        item = found[0]
        return {
            "reference": reference,
            "at": item["at"],
            "pad_count": len(item["pads"]),
            "pads": item["pads"][:12],
        }

    def near(self, point, net=None, radius=None):
        if not all(isfinite(n) for n in point) or (radius is not None and not 0 < radius <= 50):
            raise ValueError("Use finite coordinates and a search radius up to 50 mm")
        hits = [
            v
            for v in self.vias
            if (not net or v["net"] == net) and (radius is None or dist(v["at"], point) <= radius)
        ]
        hits.sort(key=lambda v: (dist(v["at"], point), v["at"]))
        return {
            "count": len(hits),
            "vias": [{**v, "distance_mm": round(dist(v["at"], point), 5)} for v in hits[:4]],
        }

    def nearest(self, point, net):
        hits = self.near(point, net)["vias"]
        if not hits:
            raise ValueError(f"No through via on {net}")
        return tuple(hits[0]["at"])

    def region(self, region, clearance_mm):
        if len(region) != 4 or not all(isfinite(n) and abs(n) <= 10000 for n in region):
            raise ValueError("Expected [xmin, ymin, xmax, ymax] in mm")
        x, y, u, v = region
        if not (0 < u - x <= 50 and 0 < v - y <= 50 and 0.2 <= clearance_mm <= 0.8):
            raise ValueError("Query up to 50 mm per side with 0.2–0.8 mm clearance")
        window = box(*region)
        layers = {}
        for side, objects in self.objects.items():
            clipped = []
            examples = []
            for kind, name, geom in objects:
                if name == "GND" or geom.distance(window) > clearance_mm:
                    continue
                clipped.append(geom.buffer(clearance_mm).intersection(window))
                examples.append(
                    {"type": kind, "net": name, "bounds_mm": [round(n, 4) for n in geom.bounds]}
                )
            layers[side] = {
                "obstacle_count": len(clipped),
                "examples": examples[:2],
                "blocked_estimate_mm2": round(union_all(clipped).area, 3),
            }
        return {
            "region": region,
            "area_mm2": round(window.area, 4),
            "inside_edge_margin": self.outline.covers(window)
            and self.outline.boundary.distance(window) >= EDGE_MARGIN,
            "layers": layers,
        }
