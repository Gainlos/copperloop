"""Measure native monitor additions without an intention file or a placement recipe."""

import csv
import io
from collections import defaultdict
from math import dist

from shapely import LineString, unary_union

from ..board import child, children
from ..transferlab import readback
from ..transferlab.contract import GRID, JOBS, need


def procurement(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = next(rows, [])
    require = {"reference", "value", "footprint", "quantity", "populate"}
    need(len(header) == len(require) and set(header) == require, "header")
    output = {}
    for row in rows:
        need(len(row) == len(header), "bill_fields")
        item = dict(zip(header, row, strict=True))
        name = item.pop("reference")
        need(name and name not in output, "duplicate_order")
        output[name] = item
    return output


def components(job, inventory):
    """Reconstruct the device roles from the names in the native project contract."""
    values = []
    orders = {}
    pins = {}
    for i, net in enumerate(JOBS[job]):
        probe = f"/PROBE{i}"
        resistors = []
        for n, source in enumerate((net, "GND")):
            name = f"R{701 + 2 * i + n}"
            part = inventory[name]
            value = part["value"]
            need(value in {str(v) + "k" for v in GRID}, "value")
            resistors.append(int(value[:-1]))
            orders[name] = dict(
                value=value, footprint="CopperLoop:R0603", quantity="1", populate="yes"
            )
            pins[name, "1"] = source
            pins[name, "2"] = probe
        port = f"TP{701 + i}"
        orders[port] = dict(
            value=f"MON{i + 1}", footprint="CopperLoop:TP15", quantity="1", populate="no"
        )
        pins[port, "1"] = probe
        values.append(dict(series_k=resistors[0], shunt_k=resistors[1]))
    return orders, pins, values


def orientation(obj):
    loc = child(obj, "at")[1:]
    need(len(loc) in (2, 3), "coordinates")
    angle = (loc[2] if len(loc) == 3 else 0) % 360
    need(angle in (0, 90, 180, 270), "rotation")
    return [*loc[:2], int(angle)]


def shift(origin, x, y):
    u, v, angle = origin
    for _ in range(angle // 90):
        x, y = y, -x
    return round(u + x, 6), round(v + y, 6)


def footprint(fp, device, ref, pins, instance):
    props = {r[1]: r[2] for r in children(fp, "property")}
    pad_only = device["populate"] == "no"
    expected = {"smd", "exclude_from_bom", "exclude_from_pos_files"} if pad_only else {"smd"}
    attrs = set(instance["attributes"])
    need(
        fp[1] == instance["footprint"] == device["footprint"]
        and props["Value"] == instance["value"] == device["value"]
        and child(fp, "layer")[1] == "B.Cu"
        and {str(x) for x in child(fp, "attr")[1:]} == expected
        and ("exclude_from_bom" in attrs) == pad_only
        and "dnp" not in attrs,
        "part_identity",
    )
    origin = orientation(fp)
    pads = children(fp, "pad")
    need(sorted(p[1] for p in pads) == (["1"] if pad_only else ["1", "2"]), "pad_count")
    for pad in pads:
        pin = pad[1]
        pos = orientation(pad)
        expected_x = 0 if pad_only else (-0.825 if pin == "1" else 0.825)
        layers = {"B.Cu", "B.Mask"} if pad_only else {"B.Cu", "B.Mask", "B.Paste"}
        need(
            pos[:2] == [expected_x, 0]
            and (pad_only or pos[2] == origin[2])
            and str(pad[2]) == "smd"
            and str(pad[3]) == ("circle" if pad_only else "roundrect")
            and child(pad, "size")[1:] == ([1.5, 1.5] if pad_only else [0.8, 0.95])
            and set(child(pad, "layers")[1:]) == layers
            and child(pad, "net")[1] == pins[ref, pin]
            and (pad_only or child(pad, "roundrect_rratio")[1] == 0.25),
            "pad",
        )
    return origin


def positions(board, orders, inventory, pins):
    found = {}
    for fp in children(board, "footprint"):
        names = [v[2] for v in children(fp, "property") if v[1] == "Reference"]
        need(len(names) == 1, "reference")
        name = names[0]
        if name in orders:
            need(name not in found, "duplicate_component")
            found[name] = footprint(fp, orders[name], name, pins, inventory[name])
    need(found.keys() == orders.keys(), "missing_device")
    return found


def stroke(rows, axes):
    """Compare the union and the total. Duplicate or retraced segments cannot disappear."""
    if not rows or any(a == b for a, b in rows):
        return False
    lines = [LineString([a, b]) for a, b in rows]
    centre = unary_union([LineString([a, b]) for a, b in axes])
    return (
        centre.equals(unary_union(lines))
        and abs(sum(s.length for s in lines) - centre.length) < 1e-7
    )


def follow(edges, point, limit):
    links = defaultdict(list)
    length = 0
    for a, b in edges:
        need(a != b, "empty_copper")
        links[a].append(b)
        links[b].append(a)
        length += dist(a, b)
    need(
        1 <= len(edges) <= limit and len(links[point]) == 1 and max(map(len, links.values())) <= 2,
        "route",
    )
    previous = None
    for _ in edges:
        options = [p for p in links[point] if p != previous]
        need(len(options) == 1, "route_break")
        previous, point = point, options[0]
    need(len(links[point]) == 1, "loop")
    return length, point


def routes(job, old, new, loc):
    sources = JOBS[job]
    rows = defaultdict(list)
    old_copper = readback.traces(old)
    new_copper = readback.traces(new)
    need(old_copper <= new_copper, "lost_tracks")
    for net, layer, width, start, end in (new_copper - old_copper).elements():
        need(width == 0.2 and layer in ("F.Cu", "B.Cu"), "wire_width")
        rows[net, layer].append((start, end))
    drilled = {}
    old_via, new_via = readback.vias(old), readback.vias(new)
    need(old_via <= new_via, "lost_via")
    for net, x, y, drill, size, front, back in (new_via - old_via).elements():
        need(
            net in sources
            and net not in drilled
            and (drill, size, front, back) == (0.3, 0.6, "F.Cu", "B.Cu"),
            "via",
        )
        drilled[net] = (x, y)
    length = 0
    for i, net in enumerate(sources):
        series, shunt, point = loc[f"R{701 + 2 * i}"], loc[f"R{702 + 2 * i}"], loc[f"TP{701 + i}"]
        sign = next(
            (side for side in (1, -1) if tuple(shunt[:2]) == shift(series, 0, 2 * side)), None
        )
        need(
            sign
            and series[2] == shunt[2] == point[2]
            and tuple(point[:2]) == shift(series, 3.075, sign),
            "placement",
        )
        cross = [shift(series, 0.825, sign * n) for n in (0, 1, 2)]
        axes = [(cross[0], cross[2]), (cross[1], tuple(point[:2]))]
        need(stroke(rows.pop((f"/PROBE{i}", "B.Cu"), []), axes), "probe_copper")
        span, tap = follow(rows.pop((net, "B.Cu"), []), shift(series, -0.825, 0), 7)
        length += span
        if net in drilled:
            need(drilled[net] == tap, "via_offset")
            face = rows.pop((net, "F.Cu"), [])
            if face:
                length += follow(face, tap, 1)[0]
    need(not rows and length <= 40 * len(sources), "extra_routing")
    return dict(
        lead_mm=round(length, 6), vias=len(drilled), pieces=sum((new_copper - old_copper).values())
    )
