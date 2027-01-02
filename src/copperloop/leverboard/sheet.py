"""Single-sheet signal window fixture with project-local KiCad 9 symbols.

Coordinates are 50 mil grid units. Pin numbers follow the catalog's pad order.
The symbol bodies use local (upward) Y, the wire plan uses sheet (downward) Y.
"""

from uuid import NAMESPACE_URL, uuid5

FLAGS = "(exclude_from_sim no)(in_bom yes)(on_board yes)"
TABLE = (
    "(sym_lib_table (version 7)\n"
    '  (lib (name "Sense")(type "KiCad")(uri "${KIPRJMOD}/Sense.kicad_sym")'
    '(options "")(descr "Lever sense simulation fixture"))\n)\n'
)
# Ordered instances. Coordinates do not depend on the caller's dictionary ordering.
SITES = {
    "R1": (28, 44, ("V12", "LEVER")),
    "R2": (48, 44, ("LEVER", "SENSE")),
    "R3": (68, 44, ("SENSE", "GND")),
    "J3": (27, 70, ("LEVER", "GND")),
    "R4": (103, 44, ("V5", "LOW")),
    "R5": (127, 44, ("LOW", "GND")),
    "R6": (103, 68, ("V5", "HIGH")),
    "R7": (127, 68, ("HIGH", "GND")),
    "U1": (181, 61, ("BRAKE", "LOW", "SENSE", "GND", "HIGH", "SENSE", "BRAKE", "V12")),
    "J5": (28, 110, ("V12", "V5", "BRAKE", "GND")),
    "R8": (86, 110, ("V5", "BRAKE")),
    "C1": (142, 110, ("V12", "GND")),
    "C2": (195, 110, ("V5", "GND")),
}


def _id(*tokens):
    return str(uuid5(NAMESPACE_URL, "urn:copperloop:sense:1:" + ":".join(map(str, tokens))))


ROOT = _id("sheet")


def uid(ref):
    """Use '/' + uid(ref) as the corresponding footprint path."""
    return _id("symbol", ref)


def _num(v):
    return f"{v * 1.27:.4f}".rstrip("0").rstrip(".")


def _point(x, y):
    return _num(x) + " " + _num(y)


def _quote(s):
    if type(s) is not str or not s.isprintable():
        raise ValueError("symbol text")
    return '"' + s.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"') + '"'


def _fields(ref, data, x, y, offset):
    out = []
    for label, value, dy in (
        ("Reference", ref, -offset),
        ("Value", data["value"], offset),
        ("Footprint", data["footprint"], 0),
        ("Datasheet", "", 0),
        ("Description", "", 0),
        ("MPN", data["mpn"], 0),
        ("Manufacturer", data["manufacturer"], 0),
    ):
        size = min(1.35, round(17 / max(1, len(value)), 3)) if dy else 1.27
        if ref in ("J", "U") and dy:
            size = 1.28
        hide = "" if dy else "(hide yes)"
        out.append(
            f'(property "{label}" {_quote(value)} (at {_point(x, y + dy)} 0)'
            f"(effects(font(size {size} {size})){hide}))"
        )
    return "".join(out)


def _draw(tag, content):
    return f"({tag}{content}(stroke(width 0.27)(type default))(fill(type none)))"


def _box(w, h):
    return _draw("rectangle", f"(start {_point(-w, h)})(end {_point(w, -h)})")


def _line(x, y, x2, y2):
    return _draw("polyline", f"(pts(xy {_point(x, y)})(xy {_point(x2, y2)}))")


def _geometry(ref):
    """Each pin tuple gives its anchor, pin length and electrical type."""
    if ref[0] == "R":
        return _box(2.5, 0.95), [(-5, 0, 2.5, "passive"), (5, 0, 2.5, "passive")], 3.3
    if ref[0] == "C":
        return (
            _line(-0.5, -1.7, -0.5, 1.7) + _line(0.5, -1.7, 0.5, 1.7),
            [(-5, 0, 4.5, "passive"), (5, 0, 4.5, "passive")],
            3.7,
        )
    if ref[0] == "J":
        pins = []
        ordinates = (4, -4) if ref == "J3" else (9, 3, -3, -9)
        body = _box(3, ordinates[0] + 2)
        for i, y in enumerate(ordinates):
            body += _draw("circle", f"(center {_point(0, y)})(radius {_num(0.75)})")
            body += _line(0.75, y, 3, y)
            pins.append((7, y, 4, "power_out" if ref == "J5" and i != 2 else "passive"))
        return body, pins, ordinates[0] + 4.5
    return (
        _box(10, 13),
        [
            (14, 10, 4, "open_collector"),
            (-14, 10, 4, "input"),
            (-14, 4, 4, "input"),
            (14, -4, 4, "power_in"),
            (-14, -10, 4, "input"),
            (-14, -4, 4, "input"),
            (14, -10, 4, "open_collector"),
            (14, 4, 4, "power_in"),
        ],
        16,
    )


def _symbol(ref, part, embedded):
    shape, points, offset = _geometry(ref)
    name = "Cell_" + ref
    symbol = ("Sense:" if embedded else "") + name
    flags = "(pin_numbers(hide yes))" if ref[0] in "RC" else ""
    flags += "(pin_names(offset 0.9))" if ref == "U1" else "(pin_names(offset 0)(hide yes))"
    pins = []
    for n, (x, y, length, role) in enumerate(points, 1):
        pins.append(
            f"(pin {role} line(at {_point(x, y)} {0 if x < 0 else 180})(length {_num(length)})"
            f"(name {_quote(part['pins'][n - 1])}(effects(font(size 1.12 1.12))))"
            f'(number "{n}"(effects(font(size 1 1)))))'
        )
    return (
        f'(symbol "{symbol}"{flags}{FLAGS}{_fields(ref[0], part, 0, 0, -offset)}'
        f'(symbol "{name}_0_1"{shape})(symbol "{name}_1_1"{"".join(pins)})(embedded_fonts no))'
    )


def _instance(ref, data):
    x, y, _ = SITES[ref]
    _, points, offset = _geometry(ref)
    pins = "".join(f'(pin "{n}"(uuid "{_id("pin", ref, n)}"))' for n in range(1, len(points) + 1))
    return (
        f'(symbol(lib_id "Sense:Cell_{ref}")(at {_point(x, y)} 0)(unit 1){FLAGS}(dnp no)'
        f'(uuid "{uid(ref)}"){_fields(ref, data, x, y, offset)}{pins}'
        f'(instances(project "board"(path "/{ROOT}"(reference "{ref}")(unit 1)))))'
    )


def _note(x, y, text, size=1.38, bold=False):
    ink = "18 84 90 1" if bold else "54 73 93 1"
    weight = "(bold yes)" if bold else ""
    return (
        f"(text {_quote(text)}(exclude_from_sim no)(at {_point(x, y)} 0)"
        f"(effects(font(size {size} {size}){weight}(color {ink}))(justify left bottom))"
        f'(uuid "{_id("caption", x, y)}"))'
    )


def _headers():
    yield _note(14, 18, "LEVER WINDOW", 3.15, True)
    yield _note(144, 17, "COPPERLOOP    /    ANALOG INTERFACES", 1.55)
    for x, y, right, title in (
        (14, 29, 86, "01    Lever and input divider"),
        (92, 29, 139, "02    Thresholds"),
        (145, 29, 219, "03    Window detector"),
        (14, 90, 56, "04    Bench I/O"),
        (63, 90, 110, "05    Output pull-up"),
        (117, 90, 219, "06    Local bypass"),
    ):
        yield _note(x, y, title, 1.9, True)
        yield (
            f"(polyline(pts(xy {_point(x, y + 2)})(xy {_point(right, y + 2)}))"
            "(stroke(width 0.3)(type default)(color 55 130 134 1))(fill(type none))"
            f'(uuid "{_id("rule", x, y)}"))'
        )
    yield _note(48, 67, "External contact")
    yield _note(48, 72, "1.0 k pressed")
    yield _note(48, 77, "4.7 k released")
    yield _note(14, 135, "SIMULATION FIXTURE ONLY", 1.95, True)
    yield _note(14, 141, "Do not fabricate, energize or connect to a vehicle.")
    yield _note(14, 147, "BRAKE is pulled high only inside the detection window.")


def _wiring():
    rows = []

    def wire(x, y, a, b):
        rows.append(
            f"(wire(pts(xy {_point(x, y)})(xy {_point(a, b)}))(stroke(width 0)(type default))"
            f'(uuid "{_id("wire", x, y, a, b)}"))'
        )

    def dot(x, y):
        rows.append(
            f'(junction(at {_point(x, y)})(diameter 0.8)(color 0 0 0 0)(uuid "{_id("junction", x, y)}"))'
        )

    def label(net, x, y, left=False):
        angle, align = (180, "right") if left else (0, "left")
        rows.append(
            f'(global_label "{net}"(shape passive)(at {_point(x, y)} {angle})'
            f'(effects(font(size 1.1 1.1))(justify {align}))(uuid "{_id("label", x, y)}"))'
        )

    def stub(net, x, y, offset):
        wire(x, y, x + offset, y)
        label(net, x + offset, y, offset < 0)

    for ref in ("J3", "J5", "R8", "C1", "C2"):
        x, y, nets = SITES[ref]
        for (dx, dy, _, _), net in zip(_geometry(ref)[1], nets, strict=True):
            stub(net, x + dx, y - dy, 4 if dx > 0 else -4)
    stub("V12", 23, 44, -3)
    stub("GND", 73, 44, 3)
    for x, net in ((38, "LEVER"), (58, "SENSE")):
        wire(x - 5, 44, x, 44)
        wire(x, 44, x + 5, 44)
        dot(x, 44)
        wire(x, 44, x, 54)
        label(net, x, 54)
    for y, net in ((44, "LOW"), (68, "HIGH")):
        stub("V5", 98, y, -2)
        stub("GND", 132, y, 2)
        wire(108, y, 115, y)
        wire(115, y, 122, y)
        dot(115, y)
        wire(115, y, 115, y + 10)
        label(net, 115, y + 10)
    stub("LOW", 167, 51, -5)
    stub("HIGH", 167, 71, -5)
    stub("V12", 195, 57, 3)
    stub("GND", 195, 65, 3)
    for y in (57, 65):
        wire(167, y, 162, y)
        wire(162, y, 162, 61)
    dot(162, 61)
    stub("SENSE", 162, 61, -3)
    for y in (51, 71):
        wire(195, y, 206, y)
        wire(206, y, 206, 61)
    dot(206, 61)
    stub("BRAKE", 206, 61, 3)
    return rows


def render(parts):
    """Return a self-contained KiCad root schematic with matching symbol library."""
    if set(parts) != set(SITES):
        raise ValueError("component set")
    for ref, (_, _, nets) in SITES.items():
        if tuple(parts[ref]["nets"]) != nets or len(parts[ref]["pins"]) != len(nets):
            raise ValueError("pin mapping")
    sheet = [
        f'(kicad_sch(version 20250114)(generator "copperloop")(uuid "{ROOT}")(paper "A4")',
        '(title_block(title "Lever window / simulation fixture only")(rev "01")(company "CopperLoop")'
        '(comment 1 "Not for fabrication or vehicle use"))',
        "(lib_symbols",
        *(_symbol(r, parts[r], True) for r in SITES),
        ")",
        *_headers(),
        *(_instance(r, parts[r]) for r in SITES),
        *_wiring(),
        '(sheet_instances(path "/"(page "1")))(embedded_fonts no)',
        ")",
        "",
    ]
    library = [
        '(kicad_symbol_lib(version 20241209)(generator "copperloop")',
        *(_symbol(r, parts[r], False) for r in SITES),
        ")",
        "",
    ]
    return {
        "board.kicad_sch": "\n".join(sheet).encode(),
        "Sense.kicad_sym": "\n".join(library).encode(),
        "sym-lib-table": TABLE.encode(),
    }
