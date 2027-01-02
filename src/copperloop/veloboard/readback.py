"""Independent semantic checks on a saved VP-AUX project, without running the writer.

Check the logical diagram via the actual coordinates in its embedded symbols, wires
and labels. Physical connectivity and clearance remain the job of native KiCad DRC.
"""

import csv
import io
import json
from collections import Counter, defaultdict

import sexpdata as sx

from ..hubeco.layout import children, get, require
from .sheet import SITES
from .template import PLACES

FILES = {
    "board.kicad_pro",
    "board.kicad_pcb",
    "board.kicad_sch",
    "sym-lib-table",
    "Velo.kicad_sym",
    "bom.csv",
}
COLUMNS = ["reference", "manufacturer", "mpn", "value", "footprint"]
COPPER = ["F.Cu", "B.Cu"]
RULES = dict(
    min_clearance=0.2,
    min_copper_edge_clearance=0.5,
    min_track_width=0.2,
    min_hole_clearance=0.25,
    min_hole_to_hole=0.25,
    min_through_hole_diameter=0.2,
    min_via_annular_width=0.1,
    min_via_diameter=0.5,
    min_text_height=0.75,
    min_text_thickness=0.1,
)
DEFAULT = dict(name="Default", clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3)


def _unique(rows):
    items = list(rows)
    index = dict(items)
    require(len(index) == len(items), "duplicate key")
    return index


def _root(blob, expected):
    tree = sx.loads(blob.decode())
    require(isinstance(tree, list) and str(tree[0]) == expected, expected)
    return tree


def _bill(files, parts):
    config = json.loads(files["board.kicad_pro"].decode(), object_pairs_hook=_unique)
    require(
        config
        == {
            "board": {"design_settings": {"meta": {"version": 2}, "rules": RULES}},
            "net_settings": {"classes": [DEFAULT], "meta": {"version": 4}},
            "meta": {"filename": "board.kicad_pro", "version": 3},
        },
        "project rules",
    )
    rows = csv.reader(io.StringIO(files["bom.csv"].decode()), strict=True)
    require(next(rows) == COLUMNS, "BOM columns")
    bill = _unique((row[0], row[1:]) for row in rows)
    expected = {
        ref: [item[key] for key in COLUMNS[1:]]
        for ref, item in parts.items()
        if not ref.startswith("TP")
    }
    require(bill == expected, "BOM population or stock")


def _fields(node):
    return _unique((p[1], p[2]) for p in children(node, "property"))


def _stock(node, item, ref, *, board=False):
    fields = _fields(node)
    for field, key in (("Value", "value"), ("MPN", "mpn"), ("Manufacturer", "manufacturer")):
        require(fields[field] == item[key], f"{ref} {field}")
    package = node[1] if board else fields["Footprint"]
    require(package == item["footprint"], f"{ref} package")
    if not board:
        require(str(get(node, "on_board")[1]) == "yes", f"{ref} off board")
        expected = "no" if ref.startswith("TP") else "yes"
        require(str(get(node, "in_bom")[1]) == expected, f"{ref} schematic BOM")


def _by_ref(root, kind, parts):
    refs = _unique((_fields(n)["Reference"], n) for n in children(root, kind))
    require(refs.keys() == parts.keys(), f"{kind} references")
    return refs


def _pins(symbol, cell, ref, item):
    # The diagram is unrotated. The library uses +Y up and the sheet uses +Y down.
    x, y, angle = get(symbol, "at")[1:]
    a, b, _ = SITES[ref]
    require(
        (x, y, angle) == (round(a * 1.27, 5), round(b * 1.27, 5), 0)
        and not children(symbol, "mirror"),
        f"{ref} schematic placement",
    )
    pins = _unique(
        (get(p, "number")[1], p) for unit in children(cell, "symbol") for p in children(unit, "pin")
    )
    ids = _unique((p[1], get(p, "uuid")[1]) for p in children(symbol, "pin"))
    require(
        pins.keys() == ids.keys() == {str(i + 1) for i in range(len(item["nets"]))}, f"{ref} pins"
    )
    for i, (name, net) in enumerate(zip(item["pins"], item["nets"], strict=True), 1):
        pin = pins[str(i)]
        require(get(pin, "name")[1] == name, f"{ref}.{i} pin name")
        dx, dy, _ = get(pin, "at")[1:]
        yield (round(x + dx, 5), round(y - dy, 5)), net


def _connectivity(sch, terminals):
    # Every branch in this drawing has an explicit wire end and a junction.
    graph = defaultdict(set)
    for wire in children(sch, "wire"):
        a, b = (tuple(p[1:]) for p in children(get(wire, "pts"), "xy"))
        require((a[0] == b[0]) != (a[1] == b[1]) and a not in graph[b], "wire geometry")
        graph[a].add(b)
        graph[b].add(a)
    dots = [tuple(get(p, "at")[1:]) for p in children(sch, "junction")]
    require(sorted(dots) == sorted(p for p, v in graph.items() if len(v) > 2), "junctions")
    labels = _unique((tuple(get(p, "at")[1:3]), p[1]) for p in children(sch, "global_label"))
    require(labels.keys() | terminals.keys() <= graph.keys(), "disconnected contact")
    require(all(len(v) > 1 or p in labels or p in terminals for p, v in graph.items()), "open wire")
    remaining = set(graph)
    while remaining:
        todo = [remaining.pop()]
        nets = set()
        expected = set()
        while todo:
            p = todo.pop()
            if p in labels:
                nets.add(labels[p])
            if p in terminals:
                expected.add(terminals[p])
            for adj in graph[p] & remaining:
                remaining.remove(adj)
                todo.append(adj)
        require(len(nets) == 1 and nets == expected, "schematic wiring or label")


def _diagram(files, parts):
    table = _root(files["sym-lib-table"], "sym_lib_table")
    entry = get(table, "lib")
    require(
        get(entry, "name")[1] == "Velo"
        and get(entry, "type")[1] == "KiCad"
        and get(entry, "uri")[1] == "${KIPRJMOD}/Velo.kicad_sym",
        "symbol library link",
    )
    lib = _root(files["Velo.kicad_sym"], "kicad_symbol_lib")
    sch = _root(files["board.kicad_sch"], "kicad_sch")
    require(
        not any(
            children(sch, kind)
            for kind in ("sheet", "label", "hierarchical_label", "no_connect", "bus", "bus_entry")
        ),
        "unexpected schematic objects",
    )
    cells = _unique(("Velo:" + c[1], c) for c in children(lib, "symbol"))
    cache = _unique((c[1], c[2:]) for c in children(get(sch, "lib_symbols"), "symbol"))
    require(
        cache == {key: c[2:] for key, c in cells.items()} and len(cache) == len(parts),
        "symbol cache",
    )
    terminals = []
    paths = {}
    for ref, sym in _by_ref(sch, "symbol", parts).items():
        key = get(sym, "lib_id")[1]
        require(
            key == "Velo:Cell_" + ref and str(get(sym, "dnp")[1]) == "no", f"{ref} symbol or DNP"
        )
        _stock(sym, parts[ref], ref)
        _stock(cells[key], parts[ref], ref)
        project = get(get(sym, "instances"), "project")
        path = get(project, "path")
        require(
            project[1] == "board"
            and path[1] == "/" + str(get(sch, "uuid")[1])
            and get(path, "reference")[1] == ref
            and get(sym, "unit")[1] == get(path, "unit")[1] == 1,
            f"{ref} instance",
        )
        paths[ref] = "/" + str(get(sym, "uuid")[1])
        terminals.extend(_pins(sym, cells[key], ref, parts[ref]))
    require(len(set(paths.values())) == len(parts), "duplicate symbol id")
    _connectivity(sch, _unique(terminals))
    return paths


def _at(node, x, y):
    # pcbnew truncates some mm coordinates to the previous nanometre.
    a, b, *turn = get(node, "at")[1:]
    return abs(a - x) < 0.0000011 and abs(b - y) < 0.0000011 and turn in ([], [0])


def _contacts(fp, ref, item, nets):
    probe = ref.startswith("TP")
    through = ref in {"J1", "J2", "J3", "J4", "Q1", "D2", "D3", "R16"}
    attr = (
        ["exclude_from_pos_files", "exclude_from_bom"]
        if probe
        else ["through_hole" if through else "smd"]
    )
    require(
        sorted(map(str, get(fp, "attr")[1:])) == sorted(attr) and not children(fp, "dnp"),
        f"{ref} population",
    )
    holes = Counter()
    contacts = {}
    for p in children(fp, "pad"):
        layers = get(p, "layers")[1:]
        if p[1] == "":
            # U5 exposes its thermal pad through one mask and four paste apertures.
            require(
                ref == "U5"
                and str(p[2]) == "smd"
                and len(layers) == 1
                and not children(p, "net")
                and not children(p, "pinfunction"),
                "unnumbered pad",
            )
            holes[layers[0]] += 1
            continue
        number = p[1]
        require(
            number not in contacts and number in {str(i + 1) for i in range(len(item["nets"]))},
            f"{ref} pad count",
        )
        i = int(number) - 1
        code, name = get(p, "net")[1:]
        require(
            nets[code] == name == item["nets"][i] and get(p, "pinfunction")[1] == item["pins"][i],
            f"{ref}.{number} pinout",
        )
        if through:
            pitch = 5.08 if ref.startswith("J") else 5.45 if ref == "Q1" else 10.16
            require(
                str(p[2]) == "thru_hole"
                and layers == ["*.Cu", "*.Mask"]
                and _at(p, i * pitch, 0)
                and get(p, "drill")[1] > 0,
                f"{ref} terminal",
            )
        else:
            expected = ["F.Cu"] if (ref, number) == ("U5", "9") else ["F.Cu", "F.Mask", "F.Paste"]
            if probe:
                expected = ["F.Cu", "F.Mask"]
                require(
                    _at(p, 0, 0) and str(p[3]) == "circle" and get(p, "size")[1:] == [1.5, 1.5],
                    f"{ref} test point",
                )
            require(
                str(p[2]) == "smd" and layers == expected and not children(p, "drill"),
                f"{ref} SMD layers",
            )
        contacts[number] = tuple(get(p, "at")[1:3])
    expected_holes = {"F.Mask": 1, "F.Paste": 4} if ref == "U5" else {}
    require(holes == expected_holes and len(contacts) == len(item["nets"]), f"{ref} pad coverage")
    # On these packages number down the left, then up the right. The exposed
    # thermal pad is the only centre terminal, and L1 is vertical.
    ordered = [contacts[str(i + 1)] for i in range(len(contacts))]
    if ref.startswith("U"):
        if ref == "U5":
            require(ordered.pop() == (0, 0), "thermal contact")
        left = (len(ordered) + 1) // 2
        require(
            all(x < 0 for x, y in ordered[:left])
            and all(x > 0 for x, y in ordered[left:])
            and ordered[:left] == sorted(ordered[:left])
            and ordered[left:] == sorted(ordered[left:], reverse=True),
            f"{ref} terminal order",
        )
    else:
        require(ordered == sorted(ordered), f"{ref} terminal order")
    require(len(set(ordered)) == len(ordered), f"{ref} duplicate contact")
    return len(contacts)


def _placement(board, parts, paths, nets):
    outline = get(board, "gr_rect")
    require(
        get(get(board, "general"), "thickness")[1] == 1.6
        and [row[1] for row in get(board, "layers")[1:] if row[1].endswith(".Cu")] == COPPER,
        "stackup",
    )
    require(
        get(outline, "layer")[1] == "Edge.Cuts"
        and get(outline, "start")[1:] == [80, 60]
        and get(outline, "end")[1:] == [166.5, 111.5]
        and not any(
            children(board, k) for k in ("gr_arc", "gr_line", "gr_circle", "gr_poly", "gr_curve")
        ),
        "outline",
    )
    silk = [t for t in children(board, "gr_text") if get(t, "layer")[1] == "F.SilkS"]
    count = 0
    marks = {"J1": ("+", "-"), "J2": ("12V", "5V", "G"), "J3": ("S", "G"), "J4": ("A", "K")}
    for ref, fp in _by_ref(board, "footprint", parts).items():
        item = parts[ref]
        _stock(fp, item, ref, board=True)
        x, y = PLACES[ref]
        require(get(fp, "layer")[1] == "F.Cu" and _at(fp, 80 + x, 60 + y), f"{ref} placement")
        require(
            get(fp, "path")[1] == paths[ref] and get(fp, "sheetfile")[1] == "board.kicad_sch",
            f"{ref} link",
        )
        for i, mark in enumerate(marks.get(ref, ())):
            require(
                [t[1] for t in silk if _at(t, 80 + x + 5.08 * i, 99.2)] == [mark],
                f"{ref} terminal marking",
            )
        if ref.startswith("TP"):
            dx, dy = {"TP4": (3.5, 0), "TP6": (0, -2.4)}.get(ref, (0, -2.1))
            matches = [t for t in silk if t[1] == ref]
            require(
                len(matches) == 1 and _at(matches[0], 80 + x + dx, 60 + y + dy),
                f"{ref} probe marking",
            )
        count += _contacts(fp, ref, item, nets)
    return count


def _check_polygon(poly, side):
    require(get(poly, "layer")[1] == side, f"wrong {side} fill layer")
    points = [p[1:] for p in children(get(poly, "pts"), "xy")]
    require(
        len(points) >= 3 and all(80.55 <= x <= 165.95 and 60.55 <= y <= 110.95 for x, y in points),
        f"{side} fill geometry",
    )
    double_area = sum(
        x * v - y * u for (x, y), (u, v) in zip(points, points[1:] + points[:1], strict=True)
    )
    require(abs(double_area) > 1e-6, f"degenerate {side} fill")


def _planes(board, nets):
    zones = _unique((get(z, "layer")[1], z) for z in children(board, "zone"))
    require(set(zones) == set(COPPER), "ground layers")
    filled = {}
    for side, zone in zones.items():
        require(
            nets[get(zone, "net")[1]] == get(zone, "net_name")[1] == "GND"
            and str(get(zone, "fill")[1]) == "yes"
            and str(get(zone, "connect_pads")[1]) == "yes"
            and not children(zone, "keepout")
            and get(get(zone, "connect_pads"), "clearance")[1] == 0.23
            and get(zone, "min_thickness")[1] == 0.25,
            "ground zone",
        )
        boundary = get(get(zone, "polygon"), "pts")
        require(
            [v[1:] for v in children(boundary, "xy")]
            == [[80.55, 60.55], [165.95, 60.55], [165.95, 110.95], [80.55, 110.95]],
            "zone extent",
        )
        polygons = children(zone, "filled_polygon")
        require(polygons, f"missing {side} fill")
        for poly in polygons:
            _check_polygon(poly, side)
        filled[side] = len(polygons)
    return filled


def _inside(position):
    x, y = position[1:]
    return 80 < x < 166.5 and 60 < y < 111.5


def _board(blob, parts, paths):
    board = _root(blob, "kicad_pcb")
    names = {net for item in parts.values() for net in item["nets"]}
    nets = _unique((n[1], n[2]) for n in children(board, "net"))
    require(
        nets.pop(0) == "" and len(nets) == len(names) and set(nets.values()) == names, "board nets"
    )
    count = _placement(board, parts, paths, nets)
    segments = children(board, "segment")
    vias = children(board, "via")
    require({get(s, "net")[1] for s in segments} == nets.keys() and vias, "missing routed nets")
    for s in segments:
        require(
            get(s, "layer")[1] in COPPER
            and get(s, "width")[1] >= RULES["min_track_width"]
            and _inside(get(s, "start"))
            and _inside(get(s, "end"))
            and get(s, "start")[1:] != get(s, "end")[1:],
            "segment",
        )
    for v in vias:
        require(
            get(v, "net")[1] in nets
            and _inside(get(v, "at"))
            and get(v, "layers")[1:] == COPPER
            and get(v, "size")[1] == 0.6
            and get(v, "drill")[1] == 0.3,
            "via",
        )
    return dict(
        components=len(parts),
        pads=count,
        connections=sum(len(p["nets"]) for p in parts.values()),
        nets=len(nets),
        segments=len(segments),
        vias=len(vias),
        filled=_planes(board, nets),
    )


def inspect(files: dict[str, bytes], parts: dict) -> dict:
    """Validate the six in-memory files against the caller's frozen part inventory."""
    require(
        isinstance(files, dict)
        and files.keys() == FILES
        and all(isinstance(blob, bytes) for blob in files.values()),
        "project file set",
    )
    require(
        isinstance(parts, dict) and parts.keys() == SITES.keys() == PLACES.keys(), "part inventory"
    )
    try:
        _bill(files, parts)
        paths = _diagram(files, parts)
        return _board(files["board.kicad_pcb"], parts, paths)
    except (
        csv.Error,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        StopIteration,
        AssertionError,
        sx.ExpectClosingBracket,
        sx.ExpectNothing,
        sx.ExpectSExp,
        OverflowError,
        RecursionError,
    ) as exc:
        raise ValueError("malformed KiCad project") from exc
