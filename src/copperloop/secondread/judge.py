"""Independent, bounded second read of same-sheet KiCad monitor deliveries.

Inputs are in-memory snapshots. No CopperLoop imports, file reads, external EDA
tools or participant intent. An in-scope pass is not native ERC/DRC approval.
"""

import csv
import io
import json
import math
import re
from collections import Counter, defaultdict
from itertools import product

from sexpdata import Symbol, loads

WORK = {
    "CTL01-cc": (("J1", "A5", "R1"), ("J1", "B5", "R2")),
    "PWR10-cc": (("J1", "A5", "R1"), ("J1", "B5", "R2")),
    "CTL01-pull": (("U3", "23", "R6"),),
    "PWR05-pull": (("J9", "3", "R9"),),
}
VALUES = {100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800, 2200}
RES = "CopperLoop:R0603"
TEST = "CopperLoop:TP15"


class Rejected(Exception):
    pass


class Uncertain(Exception):
    pass


def verify(ok, reason):
    if not ok:
        raise Rejected(reason)


def scope(ok, reason):
    if not ok:
        raise Uncertain(reason)


def children(node, key):
    return [x for x in node[1:] if isinstance(x, list) and x and x[0] == Symbol(key)]


def one(node, key, optional=False):
    entries = children(node, key)
    if optional and not entries:
        return None
    scope(len(entries) == 1, "unsupported_" + key)
    return entries[0]


def value(node, key, default=None):
    row = one(node, key, True)
    return row[1] if row and len(row) > 1 else default


def properties(obj):
    rows = children(obj, "property")
    props = {str(row[1]): str(row[2]).strip() for row in rows}
    verify(len(props) == len(rows), "duplicate_property")
    return props


def tag(obj):
    return str(obj[0])


def unit(x):
    scope(type(x) in (int, float) and math.isfinite(x) and abs(x) < 100000, "invalid_geometry")
    return round(x * 1000000)


def xy(row):
    return unit(row[1]), unit(row[2])


def at(node):
    row = one(node, "at")
    return (*xy(row), float(row[3]) % 360 if len(row) > 3 and type(row[3]) in (int, float) else 0.0)


def shift(origin, local):
    x, y, angle = origin
    a, b = local
    t = math.radians(angle)
    return x + round(a * math.cos(t) + b * math.sin(t)), y + round(
        b * math.cos(t) - a * math.sin(t)
    )


def freeze(item, omit=()):
    if not isinstance(item, list):
        return ("atom", str(item)) if isinstance(item, Symbol) else (type(item).__name__, item)
    return tuple(
        freeze(t, omit) for t in item if not (isinstance(t, list) and t and tag(t) in omit)
    )


def tree(data, expected):
    scope(isinstance(data, bytes) and len(data) <= 32000000, "document_size")
    obj = loads(data.decode("utf-8-sig"))
    scope(isinstance(obj, list) and obj and tag(obj) == expected, "unrecognized_document")
    return obj


def stripped(node):
    return freeze(node, ("uuid", "tstamp", "tedit", "filled_polygon", "fill_segments"))


def board_index(pcb):
    bynum = {0: ""}
    for row in children(pcb, "net"):
        if type(row[1]) is int:
            verify(len(row) == 3 and (row[1] not in bynum or bynum[row[1]] == row[2]), "net_table")
            bynum[row[1]] = row[2]

    def connection(obj):
        n = one(obj, "net", True)
        if not n:
            return ""
        if type(n[1]) is int:
            if len(n) == 3:
                verify(bynum.get(n[1], n[2]) == n[2], "inconsistent_net_code")
                return n[2]
            scope(n[1] in bynum, "unknown_net_code")
            return bynum[n[1]]
        scope(len(n) == 2 and type(n[1]) is str, "unrecognized_net")
        return n[1]

    footprints = []
    for f in children(pcb, "footprint"):
        p = properties(f)
        ref = p.get("Reference")
        if not ref:
            ref = next(
                (str(t[2]) for t in children(f, "fp_text") if str(t[1]) == "reference"), None
            )
        scope(ref is not None, "missing_pcb_reference")
        where = at(f)
        pads = []
        for pad in children(f, "pad"):
            loc = at(pad)
            pads.append(
                dict(
                    number=str(pad[1]),
                    net=connection(pad),
                    at=shift(where, loc[:2]),
                    size=xy(one(pad, "size")),
                    orientation=loc[2],
                    layers=tuple(one(pad, "layers")[1:]),
                    type=str(pad[2]),
                    shape=str(pad[3]),
                    shape_id=freeze(pad, ("net", "uuid", "tstamp", "pinfunction", "pintype")),
                )
            )
        attrs = {str(v) for row in children(f, "attr") for v in row[1:]}
        footprints.append(
            dict(
                ref=ref,
                lib=str(f[1]),
                value=p.get("Value", ""),
                at=where,
                layer=value(f, "layer"),
                pads=pads,
                attrs=attrs,
                fixed=tuple(sorted((a["shape_id"] for a in pads), key=repr)),
            )
        )
    return footprints, connection


def old_parts(a, b):
    matched = []
    remaining = list(b)
    # Ref and UUID may change. The same physical device at the same place is
    # aligned before any comparison of the pin-to-net partitions.
    for f in a:
        candidates = [
            x
            for x in remaining
            if all(f[k] == x[k] for k in ("at", "lib", "layer", "value", "fixed", "attrs"))
        ]
        verify(candidates, "legacy_component_changed")
        if len(candidates) > 1:
            candidates = [x for x in candidates if x["ref"] == f["ref"]]
        scope(len(candidates) == 1, "ambiguous_legacy_component")
        target = candidates[0]
        matched.append((f, target))
        remaining.remove(target)
    net_map = {"": ""}
    identifiers = {}
    for old, new in matched:
        if old["ref"] in identifiers and identifiers[old["ref"]] != new["ref"]:
            scope(False, "ambiguous_legacy_reference")
        identifiers[old["ref"]] = new["ref"]

        def group(p):
            return sorted(p["pads"], key=lambda a: repr(a["shape_id"]))

        for x, y in zip(group(old), group(new), strict=True):
            prev = net_map.setdefault(x["net"], y["net"])
            verify(prev == y["net"], "legacy_net_split")
    verify(len(set(net_map.values())) == len(net_map), "legacy_net_merge")
    verify(net_map.get("GND") == "GND", "ground_changed")
    verify(len(set(identifiers.values())) == len(identifiers), "duplicate_legacy_reference")
    verify(not set(identifiers.values()) & {f["ref"] for f in remaining}, "new_reference_collision")
    return net_map, identifiers, remaining


def anchors(job, old, net_map):
    slots = []
    for ref, pin, bias in WORK[job]:
        nets = {p["net"] for f in old if f["ref"] == ref for p in f["pads"] if p["number"] == pin}
        scope(len(nets) == 1, "missing_source_anchor")
        source = nets.pop()
        other = [p["net"] for f in old if f["ref"] == bias for p in f["pads"]]
        scope(source in other and len(other) == 2 and source not in ("", "GND"), "bias_anchor")
        if job.endswith("-cc"):
            scope("GND" in other, "bias_return")
        slots.append(net_map[source])
    verify(len(set(slots)) == len(slots), "legacy_input_merge")
    return slots


def _old_copper(root, net, mapping):
    result = Counter()
    for obj in root[1:]:
        if not isinstance(obj, list) or not obj:
            continue
        k = tag(obj)
        if k in {"segment", "arc", "via", "zone"}:
            key = mapping.get(net(obj), net(obj))
            rest = [
                t for t in obj if not (isinstance(t, list) and t and tag(t) in ("net", "net_name"))
            ]
            if k == "segment":
                endpoints = tuple(sorted(xy(one(obj, f)) for f in ("start", "end")))
                body = (endpoints, unit(value(obj, "width")), value(obj, "layer"))
            else:
                body = stripped(rest)
            result[k, key, body] += 1
        elif k in {"setup", "layers", "rule_area"} or (
            k.startswith("gr_") and value(obj, "layer") == "Edge.Cuts"
        ):
            result[k, "", stripped(obj)] += 1
    return result


def preserve(old, new, n0, n1, mapping):
    a = _old_copper(old, n0, mapping)
    b = _old_copper(new, n1, {})
    verify(not a - b, "legacy_copper_or_rule_changed")
    extra = b - a
    verify(all(k in ("segment", "via") for k, n, shape in extra), "extra_board_objects")
    return extra


def bill(blob):
    header = {"reference", "value", "footprint", "quantity", "populate"}
    lines = csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline=""), strict=True)
    keys = [v.strip().lower() for v in next(lines)]
    verify(len(keys) == len(header) and set(keys) == header, "bill_columns")
    data = {}
    for row in lines:
        if not row or all(not s.strip() for s in row):
            continue
        verify(len(row) == len(header), "bill_columns")
        fields = dict(zip(keys, (v.strip() for v in row), strict=True))
        ref = fields.pop("reference")
        verify(ref and ref not in data, "bill_duplicate")
        data[ref] = fields
    return data


def new_parts(extra, bom, inputs, oldnets):
    byref = {f["ref"]: f for f in extra}
    verify(len(extra) == len(byref) == 3 * len(inputs), "new_component_count")
    verify(byref.keys() == bom.keys(), "bill_reference_set")
    probes = {}
    resistors = []
    for ref, f in byref.items():
        verify(f["layer"] == "B.Cu", "component_side")
        verify(f["lib"] == TEST or "dnp" not in f["attrs"], "disabled_footprint")
        verify(f["lib"] in (RES, TEST), "package")
        test = f["lib"] == TEST
        verify(
            bom[ref]
            == dict(
                value=f["value"], footprint=f["lib"], quantity="1", populate="no" if test else "yes"
            ),
            "bill_content",
        )
        pads = f["pads"]
        verify(all(p["type"] == "smd" and "B.Cu" in p["layers"] for p in pads), "pad_layer")
        if test:
            verify(
                len(pads) == 1
                and pads[0]["shape"] == "circle"
                and pads[0]["size"] == (1500000, 1500000)
                and "B.Paste" not in pads[0]["layers"],
                "test_pad",
            )
            verify(f["value"] not in probes, "duplicate_probe")
            probes[f["value"]] = f
        else:
            verify(len(pads) == 2 and {p["number"] for p in pads} == {"1", "2"}, "resistor_pads")
            match = re.fullmatch("([1-9][0-9]{0,3})k", f["value"])
            verify(match and int(match[1]) in VALUES, "resistor_value")
            resistors.append(f)
    pairs = []
    for n, source in enumerate(inputs):
        test = probes.get("MON" + str(n + 1))
        probe = f"/PROBE{n}"
        verify(test and test["pads"][0]["net"] == probe and probe not in oldnets, "probe_net")
        found = []
        for other in (source, "GND"):
            parts = [f for f in resistors if {p["net"] for p in f["pads"]} == {other, probe}]
            verify(len(parts) == 1, "channel_topology")
            resistors.remove(parts[0])
            found.append(parts[0])
        pairs.append((*found, test))
    verify(not resistors and len(probes) == len(inputs), "component_roles")
    return byref, pairs


class Join:
    def __init__(self):
        self.parent = {}

    def get(self, item):
        a = self.parent.setdefault(item, item)
        while self.parent[a] != a:
            a = self.parent[a]
        self.parent[item] = a
        return a

    def link(self, a, b):
        self.parent[self.get(a)] = self.get(b)


def on_segment(t, a, b):
    x, y = t
    u, v = a
    w, z = b
    return (
        min(u, w) <= x <= max(u, w)
        and min(v, z) <= y <= max(v, z)
        and (x - u) * (z - v) == (y - v) * (w - u)
    )


def libraries(root):
    libs = children(one(root, "lib_symbols"), "symbol")
    out = {str(x[1]): x for x in libs}
    verify(len(out) == len(libs), "duplicate_library_symbol")
    return out


def symbol_key(obj):
    p = properties(obj)
    return (
        value(obj, "lib_id"),
        value(obj, "unit", 1),
        p.get("Value"),
        p.get("Footprint"),
        at(obj),
        str(value(obj, "mirror", "")),
        str(value(obj, "dnp", "no")),
        str(value(obj, "on_board", "yes")),
        str(value(obj, "in_bom", "yes")),
    )


def _wires(sch):
    segments = []
    for wire in children(sch, "wire"):
        points = [xy(p) for p in children(one(wire, "pts"), "xy")]
        scope(len(points) >= 2, "wire_points")
        segments.extend(zip(points[:-1], points[1:], strict=True))
    return segments


def _parts(symbol, libs):
    key = value(symbol, "lib_id")
    lib = libs.get(key)
    scope(lib is not None and not children(lib, "extends"), "unresolved_symbol_library")
    pos = at(symbol)
    mirror = str(value(symbol, "mirror", ""))
    angle = pos[2]
    scope(angle in (0, 90, 180, 270) and mirror in ("", "x", "y"), "unsupported_symbol_transform")
    choice = int(value(symbol, "unit", 1))
    pins = children(lib, "pin")
    for unit_symbol in children(lib, "symbol"):
        m = re.search(r"_(\d+)_(\d+)$", str(unit_symbol[1]))
        if not m or int(m[1]) in (0, choice) and int(m[2]) in (0, 1):
            pins.extend(children(unit_symbol, "pin"))
    out = {}
    for point in pins:
        ident = str(value(point, "number", ""))
        x, y = xy(one(point, "at"))
        if mirror == "x":
            y = -y
        if mirror == "y":
            x = -x
        co = shift(pos, (x, -y))
        scope(not ident or ident not in out or out[ident] == co, "ambiguous_pin")
        if ident:
            out[ident] = co
    return out


def _sch_refs(sch):
    return [(properties(obj).get("Reference", ""), obj) for obj in children(sch, "symbol")]


def _power(obj):
    return str(value(obj, "lib_id", "")).casefold().startswith("power:")


def protect_schematic(old, new, rename):
    oldlibs, newlibs = libraries(old), libraries(new)
    for key, lib in oldlibs.items():
        verify(key in newlibs and stripped(lib) == stripped(newlibs[key]), "old_symbol_definition")

    def old_members(sch, changes):
        members = Counter()
        for ref, row in _sch_refs(sch):
            key = "" if _power(row) else changes.get(ref, ref)
            members[key, symbol_key(row)] += 1
        return members

    verify(not old_members(old, rename) - old_members(new, {}), "old_symbol_changed")

    def routes(doc):
        fixed = Counter(("wire", *sorted(s)) for s in _wires(doc))
        for k in (
            "label",
            "global_label",
            "hierarchical_label",
            "junction",
            "no_connect",
            "bus",
            "bus_entry",
        ):
            for row in children(doc, k):
                fixed[(k, stripped(row))] += 1
        return fixed

    verify(not routes(old) - routes(new), "old_schematic_network")
    return newlibs


def verify_schematic(old, new, rename, legacy, newparts):
    scope(not children(old, "sheet") and not children(new, "sheet"), "hierarchy")
    libs = protect_schematic(old, new, rename)
    before = Counter((rename.get(r, r), symbol_key(o)) for r, o in _sch_refs(old) if not _power(o))
    occupied = defaultdict(set)
    new_links = {}
    netlabels = []
    power_ground = set()
    known = {(f["ref"], p["number"]): p["net"] for f in legacy for p in f["pads"] if p["net"]}
    # Resolve original nets via existing pad identities, not via new label text alone.
    for ref, obj in _sch_refs(new):
        if _power(obj):
            if str(value(obj, "lib_id")).split(":")[-1] == "GND":
                netlabels.append(("GND", at(obj)[:2]))
                power_ground.add(at(obj)[:2])
            continue
        p = properties(obj)
        if ref in newparts:
            verify(ref not in new_links, "duplicate_schematic_reference")
            device = newparts[ref]
            verify(
                p.get("Value") == device["value"] and p.get("Footprint") == device["lib"],
                "symbol_board_mismatch",
            )
            verify(
                str(value(obj, "on_board", "yes")) == "yes"
                and (device["lib"] == TEST or str(value(obj, "dnp", "no")) == "no"),
                "disabled_symbol",
            )
            if device["lib"] == RES:
                verify(str(value(obj, "in_bom", "yes")) == "yes", "resistor_not_in_bom")
            lookup = _parts(obj, libs)
            verify(
                len(lookup) == len(device["pads"])
                and set(lookup) == {pad["number"] for pad in device["pads"]},
                "symbol_pin_set",
            )
            new_links[ref] = lookup
        else:
            key = (ref, symbol_key(obj))
            verify(before[key] > 0, "unaccounted_symbol")
            before[key] -= 1
            if any(existing == ref for existing, _ in known):
                for num, point in _parts(obj, libs).items():
                    wire = known.get((ref, num))
                    if wire:
                        occupied[point].add(wire)
    verify(new_links.keys() == newparts.keys(), "missing_schematic_component")
    for kind in ("label", "global_label", "hierarchical_label"):
        for item in children(new, kind):
            netlabels.append((str(item[1]), xy(one(item, "at"))))
    wires = _wires(new)
    nodes = {xy(one(j, "at")) for j in children(new, "junction")}
    nodes.update(occupied)
    nodes.update(p for points in new_links.values() for p in points.values())
    nodes.update(end for pair in wires for end in pair)
    join = Join()
    for label, point in netlabels:
        nodes.add(point)
        join.link(point, ("label", label))
    for a, b in wires:
        join.link(a, b)
        for p in nodes:
            if on_segment(p, a, b):
                join.link(a, p)
    zones = defaultdict(set)
    named = defaultdict(set)
    for p, nets in occupied.items():
        zones[join.get(p)] |= nets
    for name, pt in netlabels:
        named[join.get(pt)].add(name)
    for point in power_ground:
        zones[join.get(point)].add("GND")
    observed = defaultdict(set)
    for ref, lookup in new_links.items():
        device = newparts[ref]
        # Electrical equivalence allows swapped resistor terminal numbers.
        expected = Counter(p["net"] for p in device["pads"])
        actual = []
        for p in lookup.values():
            root = join.get(p)
            oldnets = zones[root]
            labels = named[root]
            monitor = {s for s in labels if re.fullmatch(r"/?PROBE\d+", s)}
            if oldnets:
                verify(len(oldnets) == 1 and not monitor, "shorted_old_network")
                wire = next(iter(oldnets))
            elif monitor:
                verify(len(monitor) == 1 and len(labels) == 1, "conflicting_probe_labels")
                wire = "/" + next(iter(monitor)).lstrip("/")
            elif not labels:
                verify(any(on_segment(p, a, b) for a, b in wires), "schematic_pin_unwired")
                raise Uncertain("unresolved_schematic_wire")
            else:
                raise Uncertain("unresolved_schematic_terminal")
            actual.append(wire)
            observed[wire].add(root)
        verify(Counter(actual) == expected, "schematic_topology")
    for key, roots in observed.items():
        if key.startswith("/PROBE"):
            verify(len(roots) == 1, "split_schematic_probe")


def cell_shape(groups):
    for series, shunt, tp in groups:
        left = {p["net"].startswith("/PROBE"): p["at"] for p in series["pads"]}
        bottom = {p["net"].startswith("/PROBE"): p["at"] for p in shunt["pads"]}
        ok = False
        for angle, sign in product((0, 90, 180, 270), (-1, 1)):

            def world(x, y, s=sign, a=angle, pt=left[False]):
                return shift((*pt, a), (unit(x), unit(s * y)))

            if (
                left[True] == world(1.65, 0)
                and bottom[False] == world(0, 2)
                and bottom[True] == world(1.65, 2)
                and tp["pads"][0]["at"] == world(3.9, 1)
            ):
                ok = True
        verify(ok, "cell_geometry")


def conductors(extra, board, net, groups, inputs, legacy):
    lines = defaultdict(list)
    holes = defaultdict(list)
    rest = extra.copy()
    total = 0.0
    for (kind, n, description), count in extra.items():
        verify(n in inputs or n in {f"/PROBE{i}" for i in range(len(inputs))}, "unexpected_new_net")
        if kind == "segment":
            (a, b), w, layer = description
            verify(w == 200000 and layer in ("F.Cu", "B.Cu") and a != b, "lead_spec")
            verify(layer == "B.Cu" or n in inputs, "front_probe")
            if n in inputs:
                total += math.dist(a, b) * count / 1e6
            lines[n].extend([(layer, a, b)] * count)
    verify(total <= 40 * len(groups) + 0.000001, "lead_limit")
    for via in children(board, "via"):
        role = net(via)
        signature = (
            "via",
            role,
            stripped(
                [
                    r
                    for r in via
                    if not (isinstance(r, list) and r and tag(r) in ("net", "net_name"))
                ]
            ),
        )
        if rest[signature]:
            rest[signature] -= 1
            verify(
                role in inputs
                and unit(value(via, "size")) == 600000
                and unit(value(via, "drill")) == 300000
                and set(one(via, "layers")[1:]) == {"F.Cu", "B.Cu"},
                "via_spec",
            )
            holes[role].append(xy(one(via, "at")))
    for idx, (res, shunt, test) in enumerate(groups):
        for role in (inputs[idx], f"/PROBE{idx}"):
            ps = [p["at"] for f in (res, shunt, test) for p in f["pads"] if p["net"] == role]
            wires = lines[role]
            verify(wires, "added_net_no_trace")
            verify(len(holes[role]) <= 1, "multiple_vias")
            pointset = {(layer, pt) for layer, a, b in wires for pt in (a, b)}
            pointset.update(("B.Cu", point) for point in ps)
            link = Join()
            for hole in holes[role]:
                pointset.update({("F.Cu", hole), ("B.Cu", hole)})
                link.link(("F.Cu", hole), ("B.Cu", hole))
            for layer, a, b in wires:
                for face, p in pointset:
                    if face == layer and on_segment(p, a, b):
                        link.link((layer, a), (layer, p))
            roots = {link.get(("B.Cu", p)) for p in ps}
            if len(roots) != 1:
                # Distinguish missing copper from an off-centre, unmodelled contact.
                hits = [
                    any(face == "B.Cu" and on_segment(p, a, b) for face, a, b in wires) for p in ps
                ]
                if not all(hits):

                    def near(p, a, b):
                        t = max(
                            0.0,
                            min(
                                1.0,
                                sum((u - v) * (w - v) for u, v, w in zip(p, a, b, strict=True))
                                / sum((u - v) ** 2 for u, v in zip(a, b, strict=True)),
                            ),
                        )
                        return math.dist(
                            p, tuple(u + t * (v - u) for u, v in zip(a, b, strict=True))
                        )

                    for p, hit in zip(ps, hits, strict=True):
                        if not hit:
                            verify(
                                any(
                                    face == "B.Cu" and near(p, a, b) <= 860000
                                    for face, a, b in wires
                                ),
                                "probe_disconnected",
                            )
                raise Uncertain("off_center_contact")
            if role in inputs:
                anchor = False
                for face, pt in pointset:
                    if link.get((face, pt)) not in roots:
                        continue
                    for segment in children(board, "segment"):
                        if net(segment) != role or value(segment, "layer") != face:
                            continue
                        a, b = xy(one(segment, "start")), xy(one(segment, "end"))
                        if (face, a, b) in wires or (face, b, a) in wires:
                            continue
                        if on_segment(pt, a, b):
                            anchor = True
                    for f in legacy:
                        if any(
                            p["net"] == role
                            and p["at"] == pt
                            and (face in p["layers"] or "*.Cu" in p["layers"])
                            for p in f["pads"]
                        ):
                            anchor = True
                scope(anchor, "off_center_or_unverified_tap")
            scope(all(link.get(p) in roots for p in pointset), "unverified_copper_island")


def edge_error(high, low, rtop, rbot, cleg, cport, final_high, deadline):
    # Response to the DC change of a two-node passive divider. Constants
    # are in kΩ and pF, times in ns. The downstream derivative starts at 0.
    r = (high if final_high else low)[1]

    def values(src):
        e, res = src
        scale = e / (res + rtop + rbot)
        return scale * (rtop + rbot), scale * rbot

    x, y = values(high)
    u, v = values(low)
    k = (1 / r + 1 / rtop) / cleg
    m = (1 / rtop + 1 / rbot) / cport
    g = (1 / r / rtop + 1 / r / rbot + 1 / rtop / rbot) / (cleg * cport)
    fast = ((k + m) + math.sqrt((k + m) ** 2 - 4 * g)) / 2
    slow = g / fast

    def residue(t, rate):
        return ((fast - rate) * math.exp(-slow * t) + (rate - slow) * math.exp(-fast * t)) / (
            fast - slow
        )

    return abs(residue(1.25 * math.log(10) * r * cleg, k - (y - v) / (x - u) / rtop / cleg)), abs(
        residue(deadline, 0.0)
    )


def electrical(channels, cc, tolerance):
    choices = ((0.95, 1.05), (0.99, 1.01), (0.99, 1.01)) if tolerance else ((1.0,), (1.0,), (1.0,))
    level = (0.66, 0.85) if cc else (0.50, 0.72)
    floor = 0.05 if cc else 0.45
    worst = {}

    def check(key, margin):
        worst[key] = min(worst.get(key, math.inf), margin)

    gains = []
    for entry in channels:
        for r, a, b, d in product(*choices, (10.0, 22.0, 56.0) if cc else (0.02, 0.08)):
            pull = (5.1 if cc else 10.0) * r
            feed = entry["series_k"] * a
            return_path = entry["shunt_k"] * b
            common = pull * d / (pull + d)
            high = (pull / (pull + d), common) if cc else (1.0, pull)
            low = (0.0, pull) if cc else (d / (pull + d), common)
            for state in (high, low):
                check("short_loss", (0.03 if cc else 0.05) - state[1] / (state[1] + feed))
            for load in (2000.0, 10000.0, math.inf) if cc else (1000.0, 4700.0, math.inf):
                ground = 1 / (1 / load + 1 / return_path)
                for e, req in (high, low):
                    if e:
                        check("old_loss", (0.01 if cc else 0.025) - req / (req + feed + ground))
                if math.isinf(load):
                    continue
                gain = ground / (high[1] + feed + ground)
                gains.append(gain)
                bottom = low[0] * ground / (low[1] + feed + ground)
                check("high", min(gain - level[0], level[1] - gain))
                check("low", 0.01 - bottom)
                check("swing", high[0] * gain - bottom - floor)
                for c1, c2, direction in product(
                    (10.0, 50.0), (10.0, 50.0) if cc else (10.0, 40.0), (True, False)
                ):
                    r1, r2 = edge_error(
                        high, low, feed, ground, c1, c2, direction, 60000.0 if cc else 25000.0
                    )
                    check("legacy_step", 0.1 - r1)
                    check("port_step", 0.05 - r2)
    if cc:
        check("channel_spread", 0.09 - max(gains) + min(gains))
    return {k: round(v, 9) for k, v in sorted(worst.items())}


def judge(before, after, paths, job):
    checks = {}
    reasons = []
    result = dict(
        checks=checks,
        issues=reasons,
        channels=[],
        limits=[
            "Single sheet and embedded symbols. Linkage via actual terminal contacts.",
            "Relative shape and centerline connectivity, no full geometry or refill solver.",
            "No ERC, DRC, ground-plane connectivity, hidden-pin, library or vendor validation.",
            "Discrete ideal passive fixture only. No physical-device claims.",
        ],
    )

    def run(label, action):
        try:
            value = action()
        except Rejected as exc:
            checks[label] = False
            reasons.append(str(exc))
        except Uncertain as exc:
            checks[label] = None
            reasons.append(str(exc))
        except (
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            ArithmeticError,
            StopIteration,
            AttributeError,
            RecursionError,
            csv.Error,
            AssertionError,
        ):
            checks[label] = None
            reasons.append("unsupported_" + label)
        except Exception as exc:
            checks[label] = None
            reasons.append("parser_exception_" + type(exc).__name__)
        else:
            checks[label] = True
            return value

    def inputs():
        scope(job in WORK, "unknown_job")
        board, schematic = paths["pcb"], paths["schematic"]
        verify(all(p in after for p in (board, schematic, "monitor-bom.csv")), "missing_delivery")
        old, new = (tree(s[board], "kicad_pcb") for s in (before, after))
        return old, new, *board_index(old), *board_index(new)

    state = run("documents", inputs)
    if state:
        old, new, a, n0, b, n1 = state

        def rules():
            project = paths.get("project")
            if project in before and project in after and before[project] != after[project]:
                pre, post = (json.loads(board[project]) for board in (before, after))
                for k in ("board", "erc", "net_settings", "schematic"):
                    verify(pre.get(k) == post.get(k), "project_rules_changed")

        run("rules", rules)
        mapping = run("old_components_and_networks", lambda: old_parts(a, b))
        if mapping:
            nets, rename, extra = mapping
            legacy = [f for f in b if f not in extra]
            sources = run("anchors", lambda: anchors(job, a, nets))
            tracks = run("existing_copper", lambda: preserve(old, new, n0, n1, nets))
            order = run("bill", lambda: bill(after["monitor-bom.csv"]))
            if sources and order is not None:
                parts = run(
                    "extensions", lambda: new_parts(extra, order, sources, set(nets.values()))
                )
                if parts:
                    byref, groups = parts
                    values = [
                        dict(series_k=int(x["value"][:-1]), shunt_k=int(y["value"][:-1]))
                        for x, y, _ in groups
                    ]
                    result["channels"] = values
                    run("placement", lambda: cell_shape(groups))
                    if tracks is not None:
                        run(
                            "connections",
                            lambda: conductors(tracks, new, n1, groups, sources, legacy),
                        )

                    def schematic_check():
                        sch0, sch1 = (
                            tree(x[paths["schematic"]], "kicad_sch") for x in (before, after)
                        )
                        verify_schematic(sch0, sch1, rename, legacy, byref)

                    run("schematic", schematic_check)
                    for label, tol in (("nominal", False), ("endpoints", True)):

                        def screen(name=label, tolerance=tol):
                            margins = electrical(values, job.endswith("-cc"), tolerance)
                            result[name] = margins
                            verify(min(margins.values()) >= -1e-7, "fixture_" + name)
                            scope(min(margins.values()) > 1e-7, "fixture_boundary")

                        run(label, screen)
    result["status"] = (
        "fail" if False in checks.values() else "unresolved" if None in checks.values() else "pass"
    )
    result["passed"] = {"pass": True, "fail": False, "unresolved": None}[result["status"]]
    return result
