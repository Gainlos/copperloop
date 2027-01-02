"""Editable KiCad 9 sheet for the public VP-AUX simulation.

The drawing uses 1.27 mm units. Symbol drawings face upward in their own
coordinate system, while all placements and route vertices face downward.
Terminal order is part of the contract, including the two substrate contacts.
"""

from uuid import NAMESPACE_URL, uuid5

LIB = "Velo"
TABLE = (
    "(sym_lib_table (version 7)\n"
    '  (lib (name "Velo")(type "KiCad")(uri "${KIPRJMOD}/Velo.kicad_sym")'
    '(options "")(descr "CopperLoop VP-AUX simulation"))\n)\n'
)

# Sections read left to right. The first pin of a polarized part is explicit.
SITES = {
    "J1": (25, 74, "BAT GND"),
    "D2": (49, 70, "RAW BAT"),
    "Q1": (94, 75, "GATE RAW VIN"),
    "R15": (66, 91, "RAW GATE"),
    "D4": (106, 91, "GATE VIN"),
    "D3": (26, 124, "GATE GND"),
    "C5": (55, 124, "GATE GND"),
    "R16": (80, 124, "VIN GND"),
    "C6": (105, 124, "VIN GND"),
    "C7": (131, 124, "VIN GND"),
    "U5": (200, 84, "GND VIN ENABLE RON FB PG BST SW GND"),
    "L2": (250, 72, "SW V12"),
    "C8": (230, 80, "BST SW"),
    "C9": (268, 88, "V12 GND"),
    "C10": (290, 88, "V12 GND"),
    "R17": (184, 117, "VIN ENABLE"),
    "R18": (207, 117, "ENABLE GND"),
    "R19": (239, 117, "RON GND"),
    "C12": (281, 117, "RAMP FB"),
    "R20": (184, 138, "V12 FB"),
    "R21": (207, 138, "FB GND"),
    "R22": (256, 138, "SW RAMP"),
    "C11": (281, 138, "RAMP V12"),
    "U6": (352, 83, "V12 GND V12 GND V5"),
    "J2": (438, 81, "V12 V5 GND"),
    "C13": (336, 113, "V12 GND"),
    "C14": (373, 113, "V5 GND"),
    "R23": (424, 113, "V5 PG"),
    "C1": (336, 136, "V12 GND"),
    "C2": (373, 136, "V5 GND"),
    "J3": (25, 194, "LEVER GND"),
    "R1": (50, 190, "V12 LEVER"),
    "R2": (68, 190, "LEVER SENSE"),
    "R3": (86, 190, "SENSE GND"),
    "R4": (39, 218, "V5 LOW"),
    "R5": (64, 218, "LOW GND"),
    "R6": (39, 240, "V5 HIGH"),
    "R7": (64, 240, "HIGH GND"),
    "U1": (113, 214, "BRAKE LOW SENSE GND HIGH SENSE BRAKE V12"),
    "R8": (113, 245, "V5 BRAKE"),
    "R9": (181, 189, "V5 V3"),
    "U4": (214, 189, "V3 GND GND"),
    "C4": (269, 189, "V5 GND"),
    "R11": (184, 219, "V3 TAIL"),
    "R12": (209, 219, "TAIL GND"),
    "R13": (184, 242, "V3 DIM"),
    "TH1": (209, 242, "DIM GND"),
    "U3": (269, 229, "DIM GND TAIL CTRL V5 BRAKE"),
    "U2": (351, 210, "SWL GND CTRL I_LED V12"),
    "J4": (439, 205, "I_LED LED_K"),
    "R10": (389, 185, "V12 I_LED"),
    "L1": (411, 209, "LED_K SWL"),
    "D1": (389, 238, "V12 SWL"),
    "C3": (350, 242, "V12 GND"),
    **{
        f"TP{i}": (30 + 43 * i, 291, net)
        for i, net in enumerate(("VIN", "V12", "V5", "LEVER", "I_LED", "GND"), 1)
    },
}

VERTICAL = {"D3", "C5", "R16", "C6", "C7", "C9", "C10"}


def _id(*tokens):
    return str(uuid5(NAMESPACE_URL, "urn:copperloop:vp-aux:1:" + ":".join(map(str, tokens))))


ROOT = _id("sheet")


def uid(ref):
    """Pair a board footprint to this schematic using '/' + uid(ref)."""
    return _id("symbol", ref)


def _point(x, y):
    return f"{x * 1.27:.5f} {y * 1.27:.5f}"


def _quote(s):
    if type(s) is not str or not s.isprintable():
        raise ValueError("symbol text")
    return '"' + s.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"') + '"'


def _flags(ref):
    bom = "no" if ref.startswith("TP") else "yes"
    return f"(exclude_from_sim no)(in_bom {bom})(on_board yes)"


def _fields(ref, data, x, y, offset, definition=False):
    # Vertical passives have their value and designator to the right.
    out = []
    for label, value, side in (
        ("Reference", ref.rstrip("0123456789") if definition else ref, -1),
        ("Value", data["value"], 1),
        ("Footprint", data["footprint"], 0),
        ("Datasheet", "", 0),
        ("Description", "", 0),
        ("Manufacturer", data["manufacturer"], 0),
        ("MPN", data["mpn"], 0),
    ):
        vertical = ref in VERTICAL and side
        dy = side * (1.4 if vertical else offset)
        dx = 3.2 if vertical else 0
        px = x + dx
        py = y - dy if definition else y + dy
        hidden = not side or (ref.startswith("TP") and side == 1)
        hide = "(hide yes)" if hidden else ""
        align = "(justify left)" if vertical else ""
        size = 1.5 if side == -1 else 1.34
        if side == 1 and ref.startswith("D"):
            size = 1.16
        out.append(
            f'(property "{label}" {_quote(value)} (at {_point(px, py)} 0)'
            f"(effects(font(size {size} {size})){align}{hide}))"
        )
    return "".join(out)


def _draw(tag, content, fill="none"):
    return f"({tag}{content}(stroke(width 0.3)(type default))(fill(type {fill})))"


def _rect(w, h, fill="none"):
    return _draw("rectangle", f"(start {_point(-w, h)})(end {_point(w, -h)})", fill)


def _line(*points):
    pts = "".join(f"(xy {_point(*pt)})" for pt in points)
    return _draw("polyline", f"(pts{pts})")


def _circle(x, y, r):
    return _draw("circle", f"(center {_point(x, y)})(radius {r * 1.27})")


def _dip(w, h, terminals):
    return (
        _rect(w, h, "background"),
        [(side * (w + 4), y, 4, role) for side, y, role in terminals],
        h + 3,
    )


def _geometry(ref):
    # Pin sequence is always physical pad order. Pin Y is positive upward.
    if ref.startswith("TP"):
        return _circle(0, 0, 1.1), [(5, 0, 3.9, "passive")], 3.7
    if ref.startswith("J"):
        dim = 3 if ref == "J2" else 2
        height = 6 if dim == 3 else 4
        side = -1 if ref in ("J2", "J4") else 1
        body = _rect(3, height + 2.5)
        pins = []
        for idx in range(dim):
            h = height - 2 * height * idx / (dim - 1)
            body += _circle(0, h, 0.95) + _line((side * 0.95, h), (side * 3, h))
            pins.append((side * 7, h, 4, "power_out" if ref == "J1" else "passive"))
        return body, pins, height + 5.5
    if ref == "U5":
        return _dip(
            11,
            15,
            [
                (-1, -6, "power_in"),
                (-1, 12, "power_in"),
                (-1, 6, "input"),
                (-1, 0, "passive"),
                (1, 0, "input"),
                (1, -6, "open_collector"),
                (1, 6, "passive"),
                (1, 12, "output"),
                (-1, -12, "power_in"),
            ],
        )
    if ref == "Q1":
        return _dip(10, 8, [(-1, -5, "input"), (-1, 5, "passive"), (1, 5, "power_out")])
    if ref == "U6":
        return _dip(
            11,
            11,
            [
                (-1, 8, "input"),
                (-1, -8, "power_in"),
                (-1, 1, "input"),
                (1, -8, "passive"),
                (1, 8, "power_out"),
            ],
        )
    if ref == "U1":
        return _dip(
            11,
            15,
            [
                (1, 12, "open_collector"),
                (-1, 12, "input"),
                (-1, 4, "input"),
                (1, -4, "power_in"),
                (-1, -12, "input"),
                (-1, -4, "input"),
                (1, -12, "open_collector"),
                (1, 4, "input"),
            ],
        )
    if ref == "U4":
        return _dip(14, 7, [(-1, 0, "passive"), (1, 4, "power_in"), (1, -4, "power_in")])
    if ref == "U3":
        return _dip(
            11,
            12,
            [
                (-1, -9, "passive"),
                (1, -9, "power_in"),
                (-1, 0, "passive"),
                (1, 0, "passive"),
                (1, 9, "power_in"),
                (-1, 9, "input"),
            ],
        )
    if ref == "U2":
        return _dip(
            11,
            12,
            [
                (1, -9, "output"),
                (-1, -9, "power_in"),
                (-1, 0, "input"),
                (1, 9, "input"),
                (-1, 9, "input"),
            ],
        )
    vertical = ref in VERTICAL
    flip = ref in ("D2", "L1")

    def pos(x, y):
        return (-y, -x) if vertical else (-x if flip else x, y)

    def line(*points):
        return _line(*(pos(x, y) for x, y in points))

    if ref.startswith(("R", "TH")):
        body = _rect(1, 2.5) if vertical else _rect(2.5, 1)
        if ref == "TH1":
            body += line((-2, -2), (2, 2), (3, 2))
        end = 2.5
    elif ref.startswith("C"):
        body = line((-0.5, -1.65), (-0.5, 1.65)) + line((0.5, -1.65), (0.5, 1.65))
        end = 0.5
    elif ref.startswith("D"):
        # The cathode (pin 1) is drawn at x = -1.6 before rotation.
        body = line((-1.6, 0), (1.6, 1.7), (1.6, -1.7), (-1.6, 0))
        body += line((-1.6, -1.7), (-1.6, 1.7))
        if ref in ("D3", "D4"):
            body += line((-1.6, -1.7), (-0.8, -2.2)) + line((-1.6, 1.7), (-2.4, 2.2))
        if ref == "D1":
            body += line((-1.6, -1.7), (-0.6, -1.7), (-0.6, -1.1))
            body += line((-1.6, 1.7), (-2.6, 1.7), (-2.6, 1.1))
        end = 1.6
    elif ref.startswith("L"):
        body = ""
        for x in (-3, -1, 1, 3):
            body += _draw(
                "arc", f"(start {_point(x - 1, 0)})(mid {_point(x, 1)})(end {_point(x + 1, 0)})"
            )
        end = 4
    else:
        raise ValueError("unexpected reference")
    pins = [(*pos(x, 0), 5 - end, "passive") for x in (-5, 5)]
    return body, pins, 4 if ref[0] in "TD" else 3.5


def _symbol(ref, part, embedded):
    shape, points, offset = _geometry(ref)
    name = "Cell_" + ref
    which = (LIB + ":" if embedded else "") + name
    flags = "(pin_numbers(hide yes))" if ref[0] in "RCLT" else ""
    flags += "(pin_names(offset 1.1))" if ref[0] in "UQ" else "(pin_names(offset 0)(hide yes))"
    pins = []
    for k, (x, y, length, role) in enumerate(points, 1):
        angle = (0 if x < 0 else 180) if x else (270 if y > 0 else 90)
        pins.append(
            f"(pin {role} line(at {_point(x, y)} {angle})(length {length * 1.27:.5f})"
            f"(name {_quote(part['pins'][k - 1])}(effects(font(size 1.22 1.22))))"
            f'(number "{k}"(effects(font(size 1.06 1.06)))))'
        )
    return (
        f'(symbol "{which}"{flags}{_flags(ref)}{_fields(ref, part, 0, 0, offset, True)}'
        f'(symbol "{name}_0_1"{shape})(symbol "{name}_1_1"{"".join(pins)})(embedded_fonts no))'
    )


def _instance(ref, data):
    x, y, _ = SITES[ref]
    _, points, offset = _geometry(ref)
    pins = "".join(f'(pin "{k}"(uuid "{_id("pin", ref, k)}"))' for k in range(1, len(points) + 1))
    return (
        f'(symbol(lib_id "{LIB}:Cell_{ref}")(at {_point(x, y)} 0)(unit 1){_flags(ref)}(dnp no)'
        f'(uuid "{uid(ref)}"){_fields(ref, data, x, y, offset)}{pins}'
        f'(instances(project "board"(path "/{ROOT}"(reference "{ref}")(unit 1)))))'
    )


def _note(x, y, text, size=1.75, bold=False):
    ink = "16 88 95 1" if bold else "63 82 103 1"
    weight = "(bold yes)" if bold else ""
    return (
        f"(text {_quote(text)}(exclude_from_sim no)(at {_point(x, y)} 0)"
        f"(effects(font(size {size} {size}){weight}(color {ink}))(justify left bottom))"
        f'(uuid "{_id("caption", x, y)}"))'
    )


def _rule(x, end, y):
    return (
        f"(polyline(pts(xy {_point(x, y)})(xy {_point(end, y)}))"
        "(stroke(width 0.36)(type default)(color 52 132 134 1))(fill(type none))"
        f'(uuid "{_id("rule", x, y)}"))'
    )


def _headers():
    yield _note(18, 23, "VP-AUX-100     /     Auxiliary power and rear lighting", 3.7, True)
    yield _note(18, 31, "COPPERLOOP     /     SIMULATION STUDY     /     ELECTRICAL OVERVIEW", 1.65)
    yield _note(316, 22, "MODEL ONLY     /     NOT FOR FABRICATION", 2.15, True)
    yield _note(316, 30, "Do not energize, fit to a vehicle or rely on this circuit for braking.")
    for x, end, y, label, caption in (
        (
            18,
            150,
            45,
            "01    Input protection",
            "J1    /    Battery input     36 to 54 V nominal range",
        ),
        (
            163,
            305,
            45,
            "02    Synchronous conversion",
            "U5    /    12 V constant-on-time buck and ripple injection",
        ),
        (
            318,
            450,
            45,
            "03    Accessory supply",
            "J2    /    12 V and 5 V accessory outputs with common return",
        ),
        (18, 150, 159, "04    Lever window", "J3    /    1 k pressed and 4.7 k released"),
        (
            163,
            305,
            159,
            "05    Current command",
            "U3    /    Select the tail level or the temperature-dependent brake level",
        ),
        (
            318,
            450,
            159,
            "06    Lamp current",
            "J4    /    Passive LED string     6 V or 8 V at 200 mA",
        ),
    ):
        yield _note(x, y, label, 2.38, True)
        yield _rule(x, end, y + 3)
        yield _note(x, y + 10, caption)
    yield _note(18, 105, "Clamp and filtering", 1.55, True)
    yield _note(408, 131, "PG open-drain", 1.53, True)
    yield _note(408, 137, "Pull-up to 5 V", 1.45)
    yield _note(105, 186, "Window output", 1.5, True)
    yield _note(105, 192, "Open collector", 1.4)
    yield _note(238, 208, "BRAKE high selects DIM", 1.43)
    yield _note(368, 252, "LED sense is measured on the high side.", 1.38)
    yield _note(18, 272, "07    Probe points", 2.38, True)
    yield _rule(18, 304, 275)
    yield _note(18, 291, "Bare copper", 1.5, True)
    yield _note(18, 296, "No fitted parts", 1.4)
    for i, name in enumerate(
        ("Protected input", "12 V rail", "5 V rail", "Lever contact", "Lamp sense", "Return")
    ):
        yield _note(69 + 43 * i, 298, name, 1.48)
    yield _note(
        18,
        307,
        "Terminal order follows the connector pad numbers.   Named signals refer to the same net across all sections.",
        1.5,
    )
    yield _note(
        18,
        314,
        "The temperature input models a local NTC only.   Transient and thermal limits require separate verification.",
        1.5,
    )


def _wiring():
    rows = []

    def wire(*points):
        for (x, y), (a, b) in zip(points[:-1], points[1:], strict=True):
            if (x == a) == (y == b):
                raise ValueError("wire shape")
            rows.append(
                f"(wire(pts(xy {_point(x, y)})(xy {_point(a, b)}))(stroke(width 0)(type default))"
                f'(uuid "{_id("wire", x, y, a, b)}"))'
            )

    def dot(*points):
        for x, y in points:
            rows.append(
                f'(junction(at {_point(x, y)})(diameter 0.83)(color 0 0 0 0)(uuid "{_id("dot", x, y)}"))'
            )

    def label(net, x, y, left=False):
        angle, align = (180, "right") if left else (0, "left")
        rows.append(
            f'(global_label "{net}"(shape passive)(at {_point(x, y)} {angle})'
            f'(effects(font(size 1.32 1.32))(justify {align}))(uuid "{_id("label", x, y)}"))'
        )

    def stub(net, x, y, dx):
        wire((x, y), (x + dx, y))
        label(net, x + dx, y, dx < 0)

    def pair(*refs):
        for ref in refs:
            x, y, nets = SITES[ref]
            for (dx, dy, _, _), name in zip(_geometry(ref)[1], nets.split(), strict=True):
                stub(name, x + dx, y - dy, 3 if dx > 0 else -3)

    def divider(x1, x2, y, mid, top, sense, bottom):
        stub(top, x1 - 5, y, -3)
        wire((x1 + 5, y), (mid, y), (x2 - 5, y))
        dot((mid, y))
        wire((mid, y), (mid, y + 7))
        label(sense, mid, y + 7)
        stub(bottom, x2 + 5, y, 3)

    # 01. Respect D2 pin 1 on the protected side of the rectifier.
    wire((32, 70), (38, 70), (44, 70))
    wire((38, 70), (38, 63))
    dot((38, 70))
    label("BAT", 38, 63)
    stub("GND", 32, 78, 3)
    wire((54, 70), (57, 70), (68, 70), (80, 70))
    dot((57, 70))
    wire((57, 70), (57, 91), (61, 91))
    wire((68, 70), (68, 63))
    dot((68, 70))
    label("RAW", 68, 63)
    wire((71, 91), (76, 91), (84, 91), (101, 91))
    wire((76, 91), (76, 80), (80, 80))
    dot((76, 91))
    wire((108, 70), (131, 70))
    stub("VIN", 131, 70, 7)
    wire((111, 91), (131, 91), (131, 70))
    dot((131, 70))
    wire((84, 91), (84, 100))
    dot((84, 91))
    label("GATE", 84, 100)
    # Parallel pairs at the gate, storage at the protected input.
    for xs, net in (((26, 55), "GATE"), ((80, 105, 131), "VIN")):
        for u in xs:
            wire((u, 119), (u, 112))
        wire(*[(u, 112) for u in xs])
        stub(net, xs[0], 112, -3)
        dot(*[(u, 112) for u in xs[:-1]])
    for u in (26, 55, 80, 105, 131):
        wire((u, 129), (u, 137))
    wire((26, 137), (55, 137), (80, 137), (105, 137), (131, 137))
    stub("GND", 131, 137, 5)
    dot((55, 137), (80, 137), (105, 137), (131, 137))
    # 02. Switch node, bootstrap and output capacitor bank.
    for y, net in ((72, "VIN"), (78, "ENABLE"), (84, "RON"), (90, "GND"), (96, "GND")):
        stub(net, 185, y, -5)
    wire((215, 72), (227, 72), (240, 72), (245, 72))
    wire((240, 72), (240, 80), (235, 80))
    dot((240, 72))
    wire((227, 72), (227, 65))
    dot((227, 72))
    label("SW", 227, 65)
    wire((215, 78), (220, 78), (220, 80), (225, 80))
    label("BST", 220, 78)
    stub("FB", 215, 84, 4)
    stub("PG", 215, 90, 4)
    wire((255, 72), (268, 72), (290, 72))
    stub("V12", 290, 72, 4)
    for x in (268, 290):
        wire((x, 72), (x, 83))
        wire((x, 93), (x, 99))
        dot((x, 72))
    wire((268, 99), (290, 99))
    stub("GND", 290, 99, 4)
    dot((290, 99))
    divider(184, 207, 117, 195, "VIN", "ENABLE", "GND")
    divider(184, 207, 138, 195, "V12", "FB", "GND")
    divider(256, 281, 138, 268, "SW", "RAMP", "V12")
    pair("R19", "C12")
    # 03. Both contacts 2 and 4 on U6 terminate at GND.
    wire((337, 75), (331, 75), (331, 82), (337, 82))
    stub("V12", 331, 75, -3)
    dot((331, 75))
    stub("GND", 337, 91, -4)
    stub("GND", 367, 91, 5)
    wire((367, 75), (392, 75), (392, 81), (431, 81))
    label("V5", 392, 75)
    stub("V12", 431, 75, -4)
    stub("GND", 431, 87, -4)
    pair("C13", "C14", "R23", "C1", "C2")
    # 04. The comparator inputs share SENSE. Both collectors drive BRAKE.
    pair("J3", "R8")
    wire((45, 190), (43, 190), (43, 182))
    label("V12", 43, 182, True)
    wire((55, 190), (59, 190), (63, 190))
    wire((73, 190), (77, 190), (81, 190))
    for x, net in ((59, "LEVER"), (77, "SENSE")):
        wire((x, 190), (x, 198))
        dot((x, 190))
        label(net, x, 198)
    stub("GND", 91, 190, 3)
    divider(39, 64, 218, 51, "V5", "LOW", "GND")
    divider(39, 64, 240, 51, "V5", "HIGH", "GND")
    stub("LOW", 98, 202, -4)
    stub("HIGH", 98, 226, -4)
    for y in (210, 218):
        wire((98, y), (92, y), (92, 214))
    stub("SENSE", 92, 214, -4)
    dot((92, 214))
    for y in (202, 226):
        wire((128, y), (136, y), (136, 214))
    stub("BRAKE", 136, 214, 4)
    dot((136, 214))
    stub("V12", 128, 210, 2)
    stub("GND", 128, 218, 2)
    # 05. Shunt reference, two command levels and the analog selector.
    stub("V5", 176, 189, -3)
    wire((186, 189), (191, 189), (196, 189))
    dot((191, 189))
    wire((191, 189), (191, 198))
    label("V3", 191, 198)
    for y in (185, 193):
        stub("GND", 232, y, 3)
    pair("C4", "U3")
    divider(184, 209, 219, 196, "V3", "TAIL", "GND")
    divider(184, 209, 242, 196, "V3", "DIM", "GND")
    # 06. High-side shunt and freewheel loop. J4 pin 1 is the anode feed.
    stub("V12", 384, 185, -4)
    wire((394, 185), (403, 185), (403, 201))
    wire((366, 201), (403, 201), (432, 201))
    dot((403, 201))
    label("I_LED", 403, 185)
    wire((416, 209), (422, 209), (432, 209))
    wire((422, 209), (422, 218))
    dot((422, 209))
    label("LED_K", 422, 218)
    wire((366, 219), (399, 219), (399, 209), (406, 209))
    wire((394, 238), (399, 238), (399, 219))
    dot((399, 219))
    label("SWL", 399, 219)
    stub("V12", 384, 238, -4)
    stub("V12", 336, 201, -3)
    stub("CTRL", 336, 210, -3)
    stub("GND", 336, 219, -3)
    pair("C3", "TP1", "TP2", "TP3", "TP4", "TP5", "TP6")
    return rows


def render(parts):
    """Return schematic, exact embedded symbol library and project-local table."""
    if set(parts) != set(SITES):
        raise ValueError("component set")
    for ref, (_, _, nets) in SITES.items():
        part = parts[ref]
        if list(part["nets"]) != nets.split() or len(part["pins"]) != len(_geometry(ref)[1]):
            raise ValueError("pin mapping " + ref)
    sheet = [
        f'(kicad_sch(version 20250114)(generator "copperloop")(uuid "{ROOT}")(paper "A2")',
        '(title_block(title "VP-AUX-100 / Simulation only")(rev "01")(company "CopperLoop")'
        '(comment 1 "Do not fabricate or energize"))',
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
        "Velo.kicad_sym": "\n".join(library).encode(),
        "sym-lib-table": TABLE.encode(),
    }
