"""Editable, project-local KiCad 10 comparator fixture on two copper layers.

The fabrication geometry below is synthetic. Distances are in millimetres.
Pin order follows the two unsuffixed single comparators in TI SLVSE13J §4.1.
DBV lands use the DBV0005A example dimensions. No external libraries are read.
"""

import json
from uuid import NAMESPACE_URL, uuid5

PROJECT = "comparator"
SCH, PCB, PRO = (f"{PROJECT}.kicad_{suffix}" for suffix in ("sch", "pcb", "pro"))
BOM = "bom.csv"
PATHS = dict(pcb=PCB, schematic=SCH, project=PRO)
PARTS = ("TLV7031DBVR", "TLV7041DBVR")
_DIVIDER = (82, 91, 100, 110, 120)
_FEEDBACK = (220, 270, 300, 330, 360, 390, 430, 470)
_PULLUP = (0, 2.2, 3.3, 4.7, 6.8, 8.2, 10, 12, 15, 18, 22, 33, 47, 68, 100)
NETS = {
    "J1": ("VDD", "GND", "SENSE", "OUT"),
    "U1": ("OUT", "GND", "REF", "SENSE", "VDD"),
    "C1": ("VDD", "GND"),
    "R1": ("VDD", "REF"),
    "R2": ("REF", "GND"),
    "R3": ("OUT", "REF"),
    "R4": ("VDD", "OUT"),
}
LANDS = {
    "J1": "Header4",
    "U1": "SOT23_5_DBV",
    "C1": "C0603",
    **{f"R{i}": "R0603" for i in range(1, 5)},
}
LOCATIONS = {
    "J1": (122.5, 109.68, 0),
    "U1": (115, 110, 0),
    "C1": (115.475, 107, 180),
    "R1": (107.5, 110.95, 0),
    "R2": (111, 113.49, 0),
    "R3": (111, 109.05, 180),
    "R4": (111, 106.3, 0),
}
OUTLINE = (103.5, 101, 129.5, 117.5)
_FONT = "(font(size 1.27 1.27))"


def validate(design: list) -> None:
    if type(design) is not list or len(design) != 5:
        raise ValueError("comparator_design")
    for value, domain in zip(design, (PARTS, _DIVIDER, _DIVIDER, _FEEDBACK, _PULLUP), strict=True):
        if not any(type(value) is type(item) and value == item for item in domain):
            raise ValueError("comparator_parts")


def _values(design):
    values = {"J1": "Monitor", "U1": design[0], "C1": "100nF"}
    for n, resistance in enumerate(design[1:], 1):
        if resistance:
            values[f"R{n}"] = f"{resistance}k"
    return values


def _uid(*parts):
    path = "/".join(map(str, parts))
    return str(uuid5(NAMESPACE_URL, "https://github.com/Gainlos/copperloop/comparator/1/" + path))


def _n(value):
    return f"{value:.6f}".rstrip("0").rstrip(".") if value else "0"


def _xy(point):
    return " ".join(map(_n, point))


def _grid(x, y):
    return _xy((1.27 * x, 1.27 * y))


def _prop(key, value, x=0, y=0, *, hide=False, angle=0):
    return (
        f'(property "{key}" "{value}" (at {_grid(x, y)} {angle})'
        f"(effects {_FONT} {'(hide yes)' if hide else ''}))"
    )


def _shape(tag, points):
    return f"({tag} {points} (stroke(width 0.3)(type default))(fill(type none)))"


def _poly(*points):
    line = "".join(f"(xy {_grid(*p)})" for p in points)
    return _shape("polyline", "(pts " + line + ")")


def _definition(kind, embedded):
    """Coordinates in this block are local to the symbol, y upward."""
    flags = "(pin_names(offset 0)(hide yes))"
    if kind in PARTS:
        prefix = "U"
        drive = "output" if kind == PARTS[0] else "open_collector"
        pins = (
            ("OUT", drive, 14, 0, 180, 5),
            ("VEE", "power_in", -3, -11, 90, 5),
            ("IN+", "input", -12, 4, 0, 5),
            ("IN-", "input", -12, -4, 0, 5),
            ("VCC", "power_in", -3, 11, 270, 5),
        )
        body = "".join(
            (
                _poly((-7, 8), (-7, -8), (9, 0), (-7, 8)),
                _poly((-6, 4), (-4, 4)),
                _poly((-5, 3), (-5, 5)),
                _poly((-6, -4), (-4, -4)),
            )
        )
    elif kind == "Header4":
        prefix = "J"
        flags = "(pin_names(offset 0.95))"
        kinds = ("power_out", "power_out", "output", "input")
        pins = [
            (name, mode, 10, 9 - i * 6, 180, 4)
            for i, (name, mode) in enumerate(zip(NETS["J1"], kinds, strict=True))
        ]
        body = _shape("rectangle", f"(start {_grid(-6, 12)})(end {_grid(6, -12)})")
    else:
        prefix = kind[0]
        flags = "(pin_numbers(hide yes))" + flags
        if kind == "C0603":
            length = 3.5
            body = _poly((-0.5, 2), (-0.5, -2)) + _poly((0.5, 2), (0.5, -2))
        else:
            length = 2
            body = _shape("rectangle", f"(start {_grid(-2, 0.8)})(end {_grid(2, -0.8)})")
        pins = (("~", "passive", -4, 0, 0, length), ("~", "passive", 4, 0, 180, length))
    symbols = []
    for number, (name, mode, x, y, angle, length) in enumerate(pins, 1):
        symbols.append(
            f"(pin {mode} line (at {_grid(x, y)} {angle})(length {_n(length * 1.27)})"
            f'(name "{name}" (effects {_FONT}))(number "{number}" (effects {_FONT})))'
        )
    fields = _prop("Reference", prefix, 0, 14) + _prop("Value", kind, 0, -14)
    fields += "".join(
        _prop(key, "", hide=True) for key in ("Footprint", "Datasheet", "Description")
    )
    lib = "Compass:" if embedded else ""
    return (
        f'(symbol "{lib}{kind}" {flags} (exclude_from_sim no)(in_bom yes)(on_board yes)'
        f'{fields}(symbol "{kind}_0_1" {body})'
        f'(symbol "{kind}_1_1" {"".join(symbols)})(embedded_fonts no))'
    )


def _instance(ref, values, x, y, angle=0, fields=None):
    kind = values[ref] if ref == "U1" else LANDS[ref]
    fields = fields or ((x, y - 2.5), (x, y + 2.5))
    counter = 90 if angle == 270 else 0
    attrs = _prop("Reference", ref, *fields[0], angle=counter) + _prop(
        "Value", values[ref], *fields[1], angle=counter
    )
    attrs += _prop("Footprint", "Compass:" + LANDS[ref], x, y, hide=True)
    attrs += "".join(_prop(key, "", x, y, hide=True) for key in ("Datasheet", "Description"))
    pins = "".join(
        f'(pin "{n}" (uuid "{_uid("pin", ref, n)}"))' for n in range(1, len(NETS[ref]) + 1)
    )
    return (
        f'(symbol(lib_id "Compass:{kind}")(at {_grid(x, y)} {angle})(unit 1)'
        f'(exclude_from_sim no)(in_bom yes)(on_board yes)(dnp no)(uuid "{_uid("symbol", ref)}")'
        f'{attrs}{pins}(instances(project "{PROJECT}"'
        f'(path "/{_uid("sheet")}" (reference "{ref}")(unit 1)))))'
    )


def _wire(a, b):
    return (
        f"(wire (pts (xy {_grid(*a)})(xy {_grid(*b)})) (stroke(width 0.18)(type default))"
        f'(uuid "{_uid("wire", *a, *b)}"))'
    )


def _label(name, x, y, left=False):
    angle, justify = (180, "right") if left else (0, "left")
    return (
        f'(global_label "{name}" (shape passive)(at {_grid(x, y)} {angle})'
        f"(effects(font(size 1.15 1.15))(justify {justify}))"
        f'(uuid "{_uid("label", x, y)}"))'
    )


def _note(x, y, label, size=1.4, bold=False):
    return (
        f'(text "{label}" (exclude_from_sim no) (at {_grid(x, y)} 0)'
        f"(effects(font(size {size} {size}) {'(bold yes)' if bold else ''})(justify left bottom))"
        f'(uuid "{_uid("note", x, y)}"))'
    )


def _junction(x, y):
    return f'(junction(at {_grid(x, y)})(diameter 0.8)(color 0 0 0 0)(uuid "{_uid("junction", x, y)}"))'


def _schematic(values):
    kinds = ("Header4", "R0603", "C0603", values["U1"])
    rows = [
        f'(kicad_sch(version 20251024)(generator "copperloop")(uuid "{_uid("sheet")}")(paper "A4")',
        '(title_block (title "Inverting level monitor")(rev "1")(company "CopperLoop"))',
        "(lib_symbols",
        *(_definition(k, True) for k in kinds),
        ")",
    ]

    def link(*points):
        rows.extend(_wire(a, b) for a, b in zip(points[:-1], points[1:], strict=True))

    def passive(ref, x, y):
        rows.append(_instance(ref, values, x, y, 270, ((x + 6, y - 1.3), (x + 6, y + 1.3))))

    rows += [
        _note(22, 19, "3.3 V    /    INVERTING LEVEL MONITOR", 2.7, True),
        _note(22, 24, "Single comparator with resistive positive feedback", 1.6),
        _note(22, 43, "01    External fixture", 1.8, True),
        _instance("J1", values, 34, 66, fields=((34, 51.5), (34, 80.5))),
    ]
    for i, name in enumerate(NETS["J1"]):
        y = 57 + 6 * i
        link((44, y), (53, y))
        rows.append(_label(name, 53, y))

    # The two divider resistors meet the feedback line at the positive input.
    rows += [
        _note(71, 43, "02    Reference", 1.8, True),
        _label("VDD", 82, 48),
        _label("GND", 82, 93),
        _label("REF", 74, 63, True),
        _label("REF", 96, 32, True),
        _junction(82, 63),
        _junction(82, 66),
        _junction(96, 66),
    ]
    passive("R1", 82, 56)
    passive("R2", 82, 81)
    link((82, 48), (82, 52))
    link((82, 60), (82, 63), (82, 66), (82, 77))
    link((82, 85), (82, 93))
    link((74, 63), (82, 63))
    link((82, 66), (96, 66), (113, 66))

    rows += [
        _instance("U1", values, 125, 70, fields=((133, 59), (133, 61.8))),
        _label("VDD", 122, 48),
        _label("GND", 122, 93),
        _label("SENSE", 103, 74, True),
        _label("OUT", 171, 70),
        _junction(148, 70),
        _instance("R3", values, 123, 32, 180),
    ]
    link((122, 48), (122, 59))
    link((122, 81), (122, 93))
    link((103, 74), (113, 74))
    link((96, 66), (96, 32), (119, 32))
    link((127, 32), (148, 32), (148, 70))
    link((139, 70), (148, 70))
    if "R4" in values:
        rows += [_label("VDD", 159, 48), _junction(159, 70)]
        passive("R4", 159, 56)
        link((159, 48), (159, 52))
        link((159, 60), (159, 70))
        link((148, 70), (159, 70), (171, 70))
    else:
        link((148, 70), (171, 70))

    rows += [
        _note(182, 43, "03    Supply bypass", 1.8, True),
        _label("VDD", 192, 48),
        _label("GND", 192, 93),
    ]
    passive("C1", 192, 70)
    link((192, 48), (192, 66))
    link((192, 74), (192, 93))
    driver = "Push-pull" if values["U1"] == PARTS[0] else "Open-drain"
    rows += [
        _note(22, 108, "Operation", 1.8, True),
        _note(
            22,
            114,
            "SENSE drives the inverting input. A rising signal switches OUT low at the upper threshold.",
        ),
        _note(
            22,
            119,
            "The external receiver load and signal source connect through J1. Resistors are 1%.",
        ),
        _note(141, 108, "Output stage", 1.8, True),
        _note(141, 114, f"{driver}    /    {values['U1']}    /    DBV-5"),
        _note(141, 119, "C1 is adjacent to the positive supply pin on U1."),
        '(sheet_instances(path "/"(page "1")))',
        ")",
    ]
    return _join(rows)


def _join(rows):
    return ("\n".join(rows) + "\n").encode("ascii")


# One land generator for the board copies and the independently editable library.
_DBV = ((-1.30, -0.95), (-1.30, 0), (-1.30, 0.95), (1.30, 0.95), (1.30, -0.95))
_HEADER = ((0, -3.81), (0, -1.27), (0, 1.27), (0, 3.81))
_CHIP = ((-0.825, 0), (0.825, 0))
# Front silk, specified as absolute positions so the rotated 0603s are unambiguous.
_LEGENDS = {
    "J1": (122.5, 103.3),
    "U1": (118.7, 109.05),
    "C1": (118.7, 107),
    "R1": (107.5, 112.8),
    "R2": (111, 115.3),
    "R3": (108.3, 109.05),
    "R4": (108.3, 106.3),
}


def _footprint(kind, ref=None, value=None):
    def key(name):
        return f'(uuid "{_uid("footprint", ref, name)}")' if ref else ""

    connector = kind == "Header4"
    device = kind == "SOT23_5_DBV"
    if connector:
        pads, body, court = _HEADER, (1.27, 5.08), (1.48, 5.32)
    elif device:
        pads, body, court = _DBV, (0.8, 1.45), (2.05, 1.70)
    else:
        pads, body, court = _CHIP, (0.8, 0.4), (1.48, 0.73)

    if ref:
        cx, cy, angle = LOCATIONS[ref]
        sx, sy = _LEGENDS[ref]
        sign = -1 if angle == 180 else 1
        legend = (sign * (sx - cx), sign * (sy - cy))
        ident = f'(uuid "{_uid("footprint", ref)}")(at {_xy((cx, cy))} {angle})(path "/{_uid("symbol", ref)}")'
    else:
        angle = 0
        legend = (0, -court[1] - 1)
        ident = '(version 20260206)(generator "copperloop")'
    rows = [f'(footprint "{"Compass:" if ref else ""}{kind}" {ident}(layer "F.Cu")']
    for field, txt, where, layer in (
        ("Reference", ref or "REF**", legend, "F.SilkS"),
        ("Value", value or kind, (0, court[1] + 1), "F.Fab"),
        ("Datasheet", "", (0, 0), "F.Fab"),
        ("Description", "", (0, 0), "F.Fab"),
    ):
        hide = "" if field == "Reference" else "(hide yes)"
        rows.append(
            f'(property "{field}" "{txt}" (at {_xy(where)} {angle})(layer "{layer}")'
            f"{hide}{key(field)}(effects(font(size 0.88 0.88)(thickness 0.14))))"
        )
    rows.append("(attr through_hole)" if connector else "(attr smd)")
    for layer, (dx, dy), stroke in (("F.CrtYd", court, 0.05), ("F.Fab", body, 0.1)):
        rows.append(
            f"(fp_rect(start {-dx} {-dy})(end {dx} {dy})(stroke(width {stroke})(type default))"
            f'(fill no)(layer "{layer}"){key(layer)})'
        )
    if device:
        rows.append(
            "(fp_circle(center -1.6 -1.73)(end -1.45 -1.73)(stroke(width 0.12)(type default))"
            f'(fill solid)(layer "F.SilkS"){key("orientation")})'
        )
    if not connector:
        half, offset = (0.8, 1.61) if device else (0.40, 0.70)
        for y in (-offset, offset):
            rows.append(
                f"(fp_line(start {-half} {y})(end {half} {y})(stroke(width 0.12)(type default))"
                f'(layer "F.SilkS"){key(f"border{y}")})'
            )
    for n, (lx, ly) in enumerate(pads, 1):
        if connector:
            style = "thru_hole rect" if n == 1 else "thru_hole circle"
            shape = '(size 1.7 1.7)(drill 1)(layers "*.Cu" "*.Mask")'
        else:
            style = "smd roundrect"
            size, ratio = ("1.10 0.60", "0.0833333333") if device else ("0.8 0.95", "0.25")
            shape = f'(size {size})(layers "F.Cu" "F.Paste" "F.Mask")(roundrect_rratio {ratio})'
        net = f'(net "{NETS[ref][n - 1]}")' if ref else ""
        rows.append(f'(pad "{n}" {style} (at {lx} {ly} {angle}){shape}{net}{key("pad" + str(n))})')
    return "\n".join([*rows, ")", ""])


def _routes(pullup):
    rows = []

    def run(net, *points, layer="F.Cu"):
        width = 0.35 if net in ("VDD", "GND") else 0.25
        for a, b in zip(points[:-1], points[1:], strict=True):
            rows.append(
                f'(segment(start {_xy(a)})(end {_xy(b)})(width {width})(layer "{layer}")'
                f'(net "{net}")(uuid "{_uid("track", net, layer, *a, *b)}"))'
            )

    # Keep the capacitor in the direct path from J1.1 to the IC supply.
    run(
        "VDD",
        (122.5, 105.87),
        (121.38, 104.75),
        (116.3, 104.75),
        (110.175, 104.75),
        (107.675, 104.75),
        (106.675, 105.75),
        (106.675, 110.95),
    )
    run("VDD", (116.3, 104.75), (116.3, 107), (116.3, 109.05))
    # The OUT escape passes between the two pad rows below the DBV body.
    run(
        "OUT",
        (111.825, 109.05),
        (113.7, 109.05),
        (114.55, 109.05),
        (115, 109.50),
        (115, 112.85),
        (115.64, 113.49),
        (122.50, 113.49),
    )
    if pullup:
        run("VDD", (110.175, 104.75), (110.175, 106.3))
        run("OUT", (111.825, 106.3), (111.825, 109.05))
    run("REF", (108.325, 110.95), (110.175, 110.95), (113.70, 110.95))
    run("REF", (110.175, 109.05), (110.175, 110.95), (110.175, 113.49))
    run("SENSE", (116.30, 110.95), (122.50, 110.95))

    # A dedicated GND return remains connected even before refilling the plane.
    vee, cap, divider = (112.55, 110), (113.6, 107), (112.9, 113.49)
    for pad, via in (((113.70, 110), vee), ((114.65, 107), cap), ((111.825, 113.49), divider)):
        run("GND", pad, via)
        rows.append(
            f'(via(at {_xy(via)})(size 0.6)(drill 0.3)(layers "F.Cu" "B.Cu")'
            f'(net "GND")(uuid "{_uid("via", *via)}"))'
        )
    run("GND", vee, (112.55, 108.05), cap, (121.09, 107), (122.5, 108.41), layer="B.Cu")
    run("GND", vee, (112.55, 113.14), divider, layer="B.Cu")
    return rows


def _silk(label, x, y):
    return (
        f'(gr_text "{label}" (at {_xy((x, y))})(layer "F.SilkS")(uuid "{_uid("silk", label)}")'
        "(effects(font(size 0.89 0.89)(thickness 0.14))))"
    )


def _board(values):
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
        f"(gr_rect(start {_xy(OUTLINE[:2])})(end {_xy(OUTLINE[2:])})(stroke(width 0.05)(type default))"
        f'(fill no)(layer "Edge.Cuts")(uuid "{_uid("outline")}"))',
        _silk("LEVEL MONITOR", 110.9, 102.8),
        _silk("3V3", 118.7, 115.6),
    ]
    for net, (_, dy) in zip(NETS["J1"], _HEADER, strict=True):
        rows.append(_silk(net, 126.2, LOCATIONS["J1"][1] + dy))
    rows.extend(_footprint(LANDS[ref], ref, value) for ref, value in values.items())
    rows.extend(_routes("R4" in values))
    rows.append(f'''(zone(net "GND")(layer "B.Cu")(uuid "{_uid("ground")}")
        (hatch edge 0.5)(connect_pads yes(clearance 0.2))(min_thickness 0.2)
        (fill yes(thermal_gap 0.3)(thermal_bridge_width 0.3))
        (polygon(pts(xy 104 101.5)(xy 129 101.5)(xy 129 117)(xy 104 117))))''')
    return _join([*rows, ")"])


def _project():
    rules = dict(
        min_clearance=0.2,
        min_track_width=0.2,
        min_copper_edge_clearance=0.5,
        min_hole_clearance=0.25,
    )
    default = dict(name="Default", clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3)
    settings = dict(
        meta=dict(filename=PRO, version=3),
        board=dict(design_settings=dict(rules=rules)),
        net_settings=dict(classes=[default], meta=dict(version=4)),
    )
    return (json.dumps(settings, indent=2, sort_keys=True) + "\n").encode()


def _libraries():
    symbols = ["Header4", "R0603", "C0603", *PARTS]
    files = {
        "Compass.kicad_sym": _join(
            [
                '(kicad_symbol_lib(version 20251024)(generator "copperloop")',
                *(_definition(kind, False) for kind in symbols),
                ")",
            ]
        )
    }
    for category, ext in (("sym", "kicad_sym"), ("fp", "pretty")):
        uri = "$" + "{KIPRJMOD}/Compass." + ext
        entry = f'(lib (name "Compass") (type "KiCad") (uri "{uri}") (options "") (descr ""))'
        files[category + "-lib-table"] = _join([f"({category}_lib_table (version 7)", entry, ")"])
    for kind in sorted(set(LANDS.values())):
        files[f"Compass.pretty/{kind}.kicad_mod"] = _footprint(kind).encode("ascii")
    return files


def emit(design: list) -> dict[str, bytes]:
    """Build a standalone editable fixture from five tightly scoped design choices."""
    validate(design)
    values = _values(design)
    csv = ["reference,value,footprint,quantity,populate"]
    csv.extend(f"{ref},{value},Compass:{LANDS[ref]},1,yes" for ref, value in sorted(values.items()))
    return {
        SCH: _schematic(values),
        PCB: _board(values),
        PRO: _project(),
        BOM: _join(csv),
        **_libraries(),
    }


def source():
    """Pristine push-pull starting point for independent native checks."""
    from copperloop.filterbench.project import Project

    return Project(PATHS.copy(), emit(["TLV7031DBVR", 100, 100, 330, 0]), {})
