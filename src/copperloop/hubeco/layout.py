"""Data-only revision of an unrotated, single-sheet public KiCad 9 baseline."""

import copy
import csv
import io
import json
from uuid import NAMESPACE_URL, uuid5

import sexpdata as sx

# reference: (source package, placement, electrical pins in numeric order)
ADDITIONS = {
    "J7": ("J6", (109.5, 38), ("A2_OUT", "GND")),
    "U11": ("U10", (100, 42), ("SYS5", "GND", "A2_EN", "A2_OK", "A2_LIMIT", "A2_OUT")),
    "C19": ("C17", (96.25, 40), ("SYS5", "GND")),
    "C20": ("C18", (103, 38), ("A2_OUT", "GND")),
    "R27": ("R24", (104.25, 42), ("A2_LIMIT", "GND")),
    "R28": ("R25", (96.25, 44), ("A2_EN", "GND")),
    "R29": ("R26", (103.5, 45.5), ("VDD3V3", "A2_OK")),
    "R30": ("R4", (99.5, 38), ("SYS5", "A2_OUT")),
    "R31": ("R24", (103.5, 34.75), ("A2_OUT", "GND")),
    "R32": ("R26", (99, 34.75), ("A2_OUT", "A2_SENSE")),
    "R33": ("R26", (94, 34.75), ("A2_SENSE", "GND")),
    "U12": ("U9", (89, 40), ("A2_ABOVE", "GND", "A2_SENSE", "A2_LOW", "REF_LOW", "VDD3V3")),
    "R34": ("R13", (93, 40), ("REF_LOW", "A2_LOW")),
    "R35": ("R26", (93, 42.5), ("A2_LOW", "GND")),
    "C21": ("C17", (90, 36.5), ("VDD3V3", "GND")),
    "U13": ("U9", (83.5, 40), ("A2_BELOW", "GND", "A2_HIGH", "A2_SENSE", "REF_HIGH", "VDD3V3")),
    "R36": ("R26", (84, 43.25), ("REF_HIGH", "A2_HIGH")),
    "R37": ("R2", (84, 45.5), ("A2_HIGH", "GND")),
    "C22": ("C17", (84, 36.5), ("VDD3V3", "GND")),
}
REPLACE = {"R27": ("RC0603FR-0766K5L", "66.5k"), "R31": ("CRCW06031K00FKEA", "1k")}
MCU = {"43": "A2_EN", "26": "A2_OK", "44": "A2_ABOVE", "45": "A2_BELOW"}
PORTS = dict(
    charger_ref="J1",
    host_ref="J2",
    aux_ref="J3",
    sys_ref="J4",
    service_ref="J5",
    accessory_ref="J6",
    accessory2_ref="J7",
)
RAW = (
    "Dockwright.pretty/Pololu_4082_top.kicad_mod",
    "Dockwright.pretty/TI_RPW0010A.kicad_mod",
    "sym-lib-table",
    "fp-lib-table",
)
FILES = (
    *RAW,
    "Dockwright.kicad_sym",
    "board.kicad_pro",
    "board.kicad_sch",
    "board.kicad_pcb",
    "bom.csv",
    "ports.json",
    "hub.c",
    "hub.h",
)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def children(node, key):
    return [a for a in node if isinstance(a, list) and str(a[0]) == key]


def get(node, key):
    (item,) = children(node, key)
    return item


def named(node, key):
    return {v[1]: v for v in children(node, key)}


def prop(node, key):
    return named(node, "property")[key][2]


def refs(node, key):
    return {prop(o, "Reference"): o for o in children(node, key)}


def uid(tag):
    return str(uuid5(NAMESPACE_URL, "https://github.com/GainLos/CopperLoop/hub/" + tag))


def rewrite_ids(node, tag):
    for i, child in enumerate(node):
        if not isinstance(child, list):
            continue
        if str(child[0]) == "uuid":
            val = uid(f"{tag}:{i}")
            child[1] = val if type(child[1]) is str else sx.Symbol(val)
        else:
            rewrite_ids(child, tag + "/" + str(i))


def encoded(node):
    return (sx.dumps(node) + "\n").encode()


def symbol_variant(old, target):
    template = copy.deepcopy(old)
    old_name = old[1].split(":")[-1]
    template[1] = old[1].replace(old_name, target)
    named(template, "property")["Value"][2] = target
    for unit in children(template, "symbol"):
        unit[1] = unit[1].replace(old_name, target)
    return template


def label(sheet, symbol, lib, number, net, *, replaces=False):
    x, y, angle = get(symbol, "at")[1:]
    require(angle == 0, "unrotated")
    (pin,) = [
        p
        for u in children(lib, "symbol")
        for p in children(u, "pin")
        if get(p, "number")[1] == number
    ]
    dx, dy, theta = get(pin, "at")[1:]
    a, b = round(x + dx, 3), round(y - dy, 3)
    if replaces:
        (cross,) = [n for n in children(sheet, "no_connect") if get(n, "at")[1:] == [a, b]]
        sheet.remove(cross)
    end = round(a + (5.08 if theta else -5.08), 3)
    direction = "left" if theta else "right"
    key = prop(symbol, "Reference") + "-" + number
    sheet.extend(
        [
            sx.loads(
                f"(wire (pts (xy {a} {b}) (xy {end} {b})) (stroke (width 0) (type default)) (uuid {uid('wire' + key)}))"
            ),
            sx.loads(
                f'(global_label "{net}" (shape bidirectional) (at {end} {b} {0 if theta else 180}) (effects (font (size 0.9 0.9)) (justify {direction})) (uuid {uid("label" + key)}))'
            ),
        ]
    )


def spec(data):
    catalog = {}
    for k, raw in data.items():
        if k.startswith("parts/"):
            for row in csv.DictReader(io.StringIO(raw.decode())):
                require(row["mpn"] not in catalog, "ambiguous catalog entry")
                catalog[row["mpn"]] = row
    return catalog


def update(board, sheet, library, catalog):
    parts = refs(board, "footprint")
    symbols = refs(sheet, "symbol")
    cache = get(sheet, "lib_symbols")
    nets = named(board, "net")
    for pad in children(parts["U5"], "pad"):
        if pad[1] in MCU:
            name = MCU[pad[1]]
            net = get(pad, "net")
            require(net[2].startswith("unconnected-"), "busy pin")
            nets[net[1]][2] = net[2] = name
            label(
                sheet,
                symbols["U5"],
                named(cache, "symbol")[get(symbols["U5"], "lib_id")[1]],
                pad[1],
                name,
                replaces=True,
            )
    identifiers = {n[2]: code for code, n in nets.items()}
    for name in ("A2_LIMIT", "A2_OUT", "A2_SENSE", "A2_LOW", "A2_HIGH", "REF_LOW", "REF_HIGH"):
        identifiers[name] = max(identifiers.values()) + 1
        board.insert(
            board.index(children(board, "footprint")[0]),
            [sx.Symbol("net"), identifiers[name], name],
        )
    for index, (ref, (source, xy, pins)) in enumerate(ADDITIONS.items()):
        sym = copy.deepcopy(symbols[source])
        footprint = copy.deepcopy(parts[source])
        rewrite_ids(sym, ref)
        rewrite_ids(footprint, ref + "pcb")
        for obj in (sym, footprint):
            named(obj, "property")["Reference"][2] = ref
        get(get(get(get(sym, "instances"), "project"), "path"), "reference")[1] = ref
        cx, cy, _ = get(sym, "at")[1:]
        tx, ty = 381, 50.8 + index * 25.4
        get(sym, "at")[1:3] = [tx, round(ty, 3)]
        for field in children(sym, "property"):
            at = get(field, "at")
            at[1:3] = [round(at[1] - cx + tx, 3), round(at[2] - cy + ty, 3)]
        get(footprint, "path")[1] = "/" + str(get(sym, "uuid")[1])
        get(footprint, "at")[1:3] = xy
        if ref in REPLACE:
            mpn, value = REPLACE[ref]
            old = prop(sym, "MPN")
            library.append(symbol_variant(named(library, "symbol")[old], mpn))
            code = get(sym, "lib_id")
            cache.append(symbol_variant(named(cache, "symbol")[code[1]], mpn))
            code[1] = "Dockwright:" + mpn
            for obj in (sym, footprint):
                fields = named(obj, "property")
                fields["Value"][2] = value
                if "MPN" in fields:
                    fields["MPN"][2] = mpn
                if ref == "R27" and "Datasheet" in fields:
                    fields["Datasheet"][2] = ""
        require(
            prop(sym, "Footprint") == footprint[1] == catalog[prop(sym, "MPN")]["footprint"],
            "package",
        )
        definition = named(cache, "symbol")[get(sym, "lib_id")[1]]
        for number, name in enumerate(pins, 1):
            pad = named(footprint, "pad")[str(number)]
            get(pad, "net")[1:] = [identifiers[name], name]
            label(sheet, sym, definition, str(number), name)
        sheet.append(sym)
        board.append(footprint)
    # Mirror shopping IDs as hidden metadata, without touching any pad geometry.
    for key, obj in refs(board, "footprint").items():
        schematic_part = refs(sheet, "symbol")[key]
        mpn = prop(schematic_part, "MPN")
        named(obj, "property")["Datasheet"][2] = prop(schematic_part, "Datasheet")
        if "MPN" not in named(obj, "property"):
            extra = sx.loads('(property "MPN" "" (at 0 0 0) (layer "F.Fab") (hide yes))')
            extra[2] = mpn
            obj.insert(obj.index(named(obj, "property")["Value"]) + 1, extra)
    # The project stem changes with the requested submission names.
    for sym in children(sheet, "symbol"):
        get(get(sym, "instances"), "project")[1] = "board"
    get(get(sheet, "title_block"), "rev")[1] = "CopperLoop development ECO"
    return identifiers


def generate(data, firmware, route):
    def load(suffix):
        return sx.loads(data["baseline/" + suffix].decode())

    board, sheet, library = map(load, ("hub.kicad_pcb", "hub.kicad_sch", "Dockwright.kicad_sym"))
    catalog = spec(data)
    identifiers = update(board, sheet, library, catalog)
    route(board, identifiers)
    out = io.StringIO()
    table = csv.writer(out, lineterminator="\n")
    table.writerow(["reference", "manufacturer", "mpn", "value", "footprint"])
    for ref, sym in sorted(refs(sheet, "symbol").items()):
        if ref.startswith("#"):
            continue
        mpn = prop(sym, "MPN")
        table.writerow(
            [ref, catalog[mpn]["manufacturer"], mpn, prop(sym, "Value"), prop(sym, "Footprint")]
        )
    project = json.loads(data["baseline/hub.kicad_pro"])
    project["meta"]["filename"] = "board.kicad_pro"
    return {
        **{k: data["baseline/" + k] for k in RAW},
        **firmware,
        "Dockwright.kicad_sym": encoded(library),
        "board.kicad_sch": encoded(sheet),
        "board.kicad_pcb": encoded(board),
        "bom.csv": out.getvalue().encode(),
        "ports.json": json.dumps(PORTS, sort_keys=True, indent=2).encode() + b"\n",
        "board.kicad_pro": json.dumps(project, sort_keys=True, indent=2).encode() + b"\n",
    }
