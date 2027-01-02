"""A self-contained, synthetic two-input carrier. KiCad 10, millimetres, integer pin IDs."""

import json
from uuid import NAMESPACE_URL, uuid5

PROJECT = "carrier"
SCH, PCB, PRO = (f"{PROJECT}.kicad_{suffix}" for suffix in ("sch", "pcb", "pro"))
OUTLINE = (100, 100, 145, 120)
LABELS = ("A", "GND", "B")
PADS = {"A": (106, 105), "GND": (106, 109), "B": (106, 113)}
NETS = {"J1": LABELS, "R1": ("A", "GND"), "R2": ("B", "GND")}
LANDS = {"J1": "Fixture3", "R1": "R0603", "R2": "R0603"}
VALUES = {"J1": "GPIO fixture", "R1": "100k", "R2": "100k"}
LOCATIONS = {"J1": (106, 109, 0), "R1": (103, 105, 180), "R2": (103, 113, 180)}
FONT = "(font (size 1.27 1.27))"


def uid(*tokens):
    key = json.dumps(tokens, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return str(uuid5(NAMESPACE_URL, "https://github.com/Gainlos/copperloop/carrier/v1/" + key))


ROOT = uid("sheet")


def _q(text):
    return json.dumps(text, ensure_ascii=False)


def _n(number):
    if type(number) not in (int, float) or not -10000 <= number <= 10000:
        raise ValueError("coordinate")
    return f"{number:.6f}".rstrip("0").rstrip(".") if number else "0"


def prop(name, value, x, y, angle=0, hidden=False):
    return (
        f"(property {_q(name)} {_q(value)} (at {_n(x)} {_n(y)} {angle}) "
        f"(effects {FONT} {'(hide yes)' if hidden else ''}))"
    )


def wire(x, y, u, v):
    if (x, y) == (u, v):
        raise ValueError("empty_wire")
    a, b, c, d = map(_n, (x, y, u, v))
    return (
        f"(wire (pts (xy {a} {b})(xy {c} {d})) (stroke (width 0)(type default)) "
        f'(uuid "{uid("wire", a, b, c, d)}"))'
    )


def label(net, x, y, angle=0):
    justify = "left" if angle in (0, 90) else "right"
    return (
        f"(global_label {_q(net)} (shape passive) (at {_n(x)} {_n(y)} {angle}) "
        f"(effects (font(size 1.016 1.016))(justify {justify})) "
        f'(uuid "{uid("label", net, _n(x), _n(y))}"))'
    )


def _definition(kind, embedded):
    connector = kind == "Fixture3"
    near, far = (-3.81, 2.54) if connector else (-2.54, 2.54)
    h = 7.62 if connector else 1.016
    prefix = "J" if connector else "R"
    pin_flags = (
        "(pin_names(offset 0.762))"
        if connector
        else "(pin_numbers(hide yes))(pin_names(offset 0)(hide yes))"
    )
    pin_specs = (
        [(5.08, 5.08, 180, "A"), (5.08, 0, 180, "GND"), (5.08, -5.08, 180, "B")]
        if connector
        else [(-5.08, 0, 0, "~"), (5.08, 0, 180, "~")]
    )
    fields = [prop("Reference", prefix, 0, h + 2.54), prop("Value", kind, 0, -h - 2.54)]
    fields.extend(prop(k, "", 0, 0, hidden=True) for k in ("Footprint", "Datasheet", "Description"))
    pins = [
        f"(pin passive line (at {x} {y} {angle})(length 2.54)"
        f'(name {_q(name)} (effects {FONT}))(number "{i}" (effects {FONT})))'
        for i, (x, y, angle, name) in enumerate(pin_specs, 1)
    ]
    return f'''(symbol "{"Carrier:" if embedded else ""}{kind}" {pin_flags}
  (exclude_from_sim no)(in_bom yes)(on_board yes)
  {" ".join(fields)}
  (symbol "{kind}_0_1" (rectangle(start {near} {h})(end {far} {-h})
    (stroke (width 0.254)(type default)) (fill(type none))))
  (symbol "{kind}_1_1" {" ".join(pins)})
  (embedded_fonts no))'''


def symbol(
    ref, value, lib_id, land, x, y, pin_count, *, angle=0, fields=None, in_bom=True, properties=None
):
    """Make a linked top-level instance. Extra field names are emitted hidden."""
    if not fields:
        fields = ((x, y - 3.81), (x, y + 3.81))
    if properties and {"Reference", "Value", "Footprint", "Datasheet", "Description"}.intersection(
        properties
    ):
        raise ValueError("duplicate_field")
    rows = [
        f"(symbol(lib_id {_q(lib_id)})(at {_n(x)} {_n(y)} {angle})(unit 1)",
        f"(exclude_from_sim no)(in_bom {'yes' if in_bom else 'no'})(on_board yes)(dnp no)",
        f'(uuid "{uid("symbol", ref)}")',
        prop("Reference", ref, *fields[0]),
        prop("Value", value, *fields[1]),
    ]
    attrs = {"Footprint": land, "Datasheet": "", "Description": ""}
    attrs.update(sorted((properties or {}).items()))
    rows.extend(prop(k, v, x, y, hidden=True) for k, v in attrs.items())
    rows.extend(f'(pin "{i}" (uuid "{uid("pin", ref, i)}"))' for i in range(1, pin_count + 1))
    rows.append(f'(instances(project "{PROJECT}"(path "/{ROOT}" (reference {_q(ref)})(unit 1)))))')
    return "\n  ".join(rows)


def schematic():
    rows = [
        f'(kicad_sch (version 20251024) (generator "copperloop") (uuid "{ROOT}") (paper "A4")',
        '(title_block (title "Two-channel GPIO carrier") (rev "1"))',
        "(lib_symbols",
        _definition("Fixture3", True),
        _definition("R0603", True),
        ")",
    ]
    for i, (text, y, size) in enumerate(
        [
            ("External fixture", 43.18, 1.778),
            ("J1 receives two independent logic signals and a shared return.", 83.82, 1.27),
        ]
    ):
        rows.append(
            f"(text {_q(text)} (exclude_from_sim no) (at 35.56 {y} 0) "
            f'(effects(font(size {size} {size}))(justify left bottom))(uuid "{uid("note", i)}"))'
        )
    rows.append(
        symbol(
            "J1",
            VALUES["J1"],
            "Carrier:Fixture3",
            "Carrier:Fixture3",
            44.45,
            63.5,
            3,
            fields=((44.45, 53.34), (44.45, 73.66)),
        )
    )
    for net, y in zip(LABELS, (58.42, 63.5, 68.58), strict=True):
        rows.extend((wire(49.53, y, 58.42, y), label(net, 58.42, y)))
    for ref, y in (("R1", 58.42), ("R2", 68.58)):
        rows.extend(
            (
                symbol(
                    ref,
                    VALUES[ref],
                    "Carrier:R0603",
                    "Carrier:R0603",
                    86.36,
                    y,
                    2,
                    fields=((86.36, y - 2.54), (86.36, y + 2.54)),
                ),
                wire(76.2, y, 81.28, y),
                label(NETS[ref][0], 76.2, y, 180),
                wire(91.44, y, 96.52, y),
                label("GND", 96.52, y),
            )
        )
    return "\n".join([*rows, '(sheet_instances(path "/"(page "1")))', ")", ""]).encode()


def footprint(kind, ref=None, *, value=None, nets=(), location=None):
    """Create a front land when ref is absent, or its linked board instance otherwise."""
    if kind not in ("Fixture3", "R0603"):
        raise ValueError("unknown_land")
    connector = kind == "Fixture3"
    placed = ref is not None

    def key(token):
        return f'(uuid "{uid("footprint", ref, token)}")' if placed else ""

    if placed:
        if len(nets) != (3 if connector else 2) or location[2] not in (0, 90, 180, 270):
            raise ValueError("footprint_interface")
        x, y, angle = location
        identity = (
            f'(uuid "{uid("footprint", ref)}")(at {_n(x)} {_n(y)} {angle})'
            f'(path "/{uid("symbol", ref)}")'
        )
    else:
        angle = 0
        identity = '(version 20260206) (generator "copperloop")'
    rows = [f'(footprint "{"Carrier:" if placed else ""}{kind}" {identity} (layer "F.Cu")']
    for name, text, dy, layer, hide in [
        ("Reference", ref if placed else "REF**", -6.35 if connector else 1.55, "F.SilkS", ""),
        ("Value", value if placed else kind, 6.35 if connector else -1.55, "F.Fab", ""),
        ("Datasheet", "", 0, "F.Fab", "(hide yes)"),
        ("Description", "", 0, "F.Fab", "(hide yes)"),
    ]:
        rows.append(
            f'(property "{name}" {_q(text)} (at 0 {dy} {angle})(layer "{layer}")'
            f"{hide}{key(name)} (effects(font(size 0.9 0.9)(thickness 0.14))))"
        )
    rows.append("(attr through_hole)" if connector else "(attr smd)")
    for layer, dx, dy, stroke in [
        ("F.CrtYd", 1.25 if connector else 1.48, 5.25 if connector else 0.73, 0.05),
        ("F.Fab", 1.05 if connector else 0.8, 5.05 if connector else 0.4, 0.10),
    ]:
        rows.append(
            f"(fp_rect(start {-dx} {-dy})(end {dx} {dy})(stroke(width {stroke})(type default))"
            f'(fill no)(layer "{layer}") {key(layer)})'
        )
    coords = ((0, -4), (0, 0), (0, 4)) if connector else ((-0.825, 0), (0.825, 0))
    for i, (x, y) in enumerate(coords, 1):
        style = (
            ("thru_hole rect" if i == 1 else "thru_hole circle") if connector else "smd roundrect"
        )
        shape = (
            '(size 1.8 1.8) (drill 0.9)(layers "*.Cu" "*.Mask")'
            if connector
            else '(size 0.8 0.95)(layers "F.Cu" "F.Paste" "F.Mask")(roundrect_rratio 0.25)'
        )
        net = f"(net {_q(nets[i - 1])})" if placed else ""
        rows.append(f'(pad "{i}" {style} (at {x} {y} {angle}) {shape} {net} {key("pad" + str(i))})')
    return "\n".join([*rows, ")", ""])


def segment(net, a, b, layer="F.Cu", width=0.25):
    return (
        f"(segment (start {_n(a[0])} {_n(a[1])})(end {_n(b[0])} {_n(b[1])})"
        f"(width {_n(width)})(layer {_q(layer)})(net {_q(net)})"
        f'(uuid "{uid("segment", net, layer, a, b)}"))'
    )


def board():
    rows = [
        """(kicad_pcb (version 20260206)(generator "copperloop")
(general (thickness 1.6)) (paper "A4")
(layers
  (0 "F.Cu" signal)(2 "B.Cu" signal)
  (13 "F.Paste" user)(15 "B.Paste" user)
  (5 "F.SilkS" user "F.Silkscreen")(7 "B.SilkS" user "B.Silkscreen")
  (1 "F.Mask" user)(3 "B.Mask" user)
  (25 "Edge.Cuts" user)(27 "Margin" user)
  (31 "F.CrtYd" user "F.Courtyard")(29 "B.CrtYd" user "B.Courtyard")
  (35 "F.Fab" user)(33 "B.Fab" user))
(setup (pad_to_mask_clearance 0))""",
        f"(gr_rect(start 100 100)(end 145 120)(stroke(width 0.05)(type default))"
        f'(fill no)(layer "Edge.Cuts")(uuid "{uid("outline")}"))',
    ]
    for ref, location in LOCATIONS.items():
        rows.append(
            footprint(LANDS[ref], ref, value=VALUES[ref], nets=NETS[ref], location=location)
        )
    for net, (_, y) in PADS.items():
        rows.append(
            f'(gr_text "{net}" (at 109.1 {y})(layer "F.SilkS")(uuid "{uid("mark", net)}")'
            "(effects(font(size 0.85 0.85)(thickness 0.13))))"
        )
    for net, y in (("A", 105), ("B", 113)):
        rows.append(segment(net, (103.825, y), PADS[net]))
        rows.append(segment("GND", (102.175, y), (102.175, 109)))
    rows.append(segment("GND", (102.175, 109), PADS["GND"]))
    rows.append(f'''(zone(net "GND")(layer "B.Cu")(uuid "{uid("ground")}")
        (hatch edge 0.5)(connect_pads yes(clearance 0.2))(min_thickness 0.2)
        (fill yes(thermal_gap 0.3)(thermal_bridge_width 0.3))
        (polygon(pts(xy 100.5 100.5)(xy 144.5 100.5)(xy 144.5 119.5)(xy 100.5 119.5))))''')
    return "\n".join([*rows, ")", ""]).encode()


def table_entry(kind, nickname, path):
    return f'(lib (name "{nickname}") (type "KiCad") (uri "${{KIPRJMOD}}/{path}") (options "") (descr ""))'


def files():
    settings = {
        "meta": {"filename": PRO, "version": 3},
        "board": {
            "design_settings": {
                "rules": {
                    "min_clearance": 0.2,
                    "min_track_width": 0.2,
                    "min_copper_edge_clearance": 0.5,
                    "min_hole_clearance": 0.25,
                }
            }
        },
        "net_settings": {
            "classes": [
                {
                    "name": "Default",
                    "clearance": 0.2,
                    "track_width": 0.25,
                    "via_diameter": 0.6,
                    "via_drill": 0.3,
                }
            ],
            "meta": {"version": 4},
        },
    }
    result = {
        PRO: (json.dumps(settings, indent=2, sort_keys=True) + "\n").encode(),
        SCH: schematic(),
        PCB: board(),
        "Carrier.kicad_sym": (
            "\n".join(
                [
                    '(kicad_symbol_lib (version 20251024)(generator "copperloop")',
                    _definition("Fixture3", False),
                    _definition("R0603", False),
                    ")",
                    "",
                ]
            )
        ).encode(),
    }
    for kind, suffix in (("sym", "kicad_sym"), ("fp", "pretty")):
        item = table_entry(kind, "Carrier", f"Carrier.{suffix}")
        result[f"{kind}-lib-table"] = f"({kind}_lib_table (version 7)\n{item}\n)\n".encode()
    for kind in ("Fixture3", "R0603"):
        result[f"Carrier.pretty/{kind}.kicad_mod"] = footprint(kind).encode()
    return result
