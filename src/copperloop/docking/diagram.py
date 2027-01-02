"""Original single-sheet Dock drawing. All editing anchors use a 50 mil grid.

render(parts) is self-contained. To edit the symbols as a project library,
also save library(parts) as Dock.kicad_sym and TABLE as sym-lib-table.
"""

from uuid import NAMESPACE_URL, uuid5

_VERSION = '(version 20250114)(generator "copperloop")'
_FLAGS = "(exclude_from_sim no)(in_bom yes)(on_board yes)"
TABLE = (
    "(sym_lib_table (version 7)\n"
    '  (lib (name "Dock")(type "KiCad")(uri "${KIPRJMOD}/Dock.kicad_sym")'
    '(options "")(descr "Pen dock symbols"))\n)\n'
)


def _id(*tokens):
    return str(uuid5(NAMESPACE_URL, "urn:copperloop:dock:1:" + ":".join(map(str, tokens))))


ROOT = _id("root")


def uid(ref: str) -> str:
    """Sheet symbol instance UUID. Use '/' + uid(ref) on the matching PCB footprint."""
    return _id("component", ref)


_FIXED = {
    "J1": (31, 42, 2, "Supply"),
    "U1": (99, 44, 5, "Regulator"),
    "J2": (197, 42, 2, "Contacts"),
    "R1": (197, 65, 2, "Shunt"),
    "U2": (60, 112, 10, "Converter"),
    "R2": (133, 105, 2, "Pullup"),
    "R3": (133, 119, 2, "Pullup"),
    "J3": (197, 112, 3, "Bus"),
}
_CAPS = tuple("C" + str(i + 1) for i in range(8))


def _quote(text):
    if type(text) is not str or not text or not text.isprintable():
        raise ValueError("invalid_text")
    return '"' + text.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"') + '"'


def _layout(parts):
    if (
        type(parts) is not dict
        or not _FIXED.keys() <= parts.keys()
        or parts.keys() - _FIXED.keys() - set(_CAPS)
    ):
        raise ValueError("component_set")
    caps = [r for r in _CAPS if r in parts]
    if len(caps) < 3:
        raise ValueError("bypass_count")
    layout = _FIXED.copy()
    # Use all of each row for 3..8 bypass devices, keeping both columns of
    # global labels clear of the pen branch on the right.
    columns = len(caps) if len(caps) <= 4 else (len(caps) + 1) // 2
    for i, ref in enumerate(caps):
        row, col = divmod(i, columns)
        count = columns if not row else len(caps) - columns
        x = 89 + round((col - (count - 1) / 2) * (38 if count == 4 else 48))
        layout[ref] = (x, 65 + 15 * row, 2, "Bypass")
    for ref, (_, _, count, _) in layout.items():
        data = parts[ref]
        if type(data) is not dict or not {"pins", "nets", "mpn", "footprint"} <= data.keys():
            raise ValueError("component_record")
        for field in ("pins", "nets"):
            if type(data[field]) not in (list, tuple) or len(data[field]) != count:
                raise ValueError("pin_count")
        for field in (data["mpn"], data["footprint"], *data["pins"]):
            _quote(field)
        for label in data["nets"]:
            if label is not None:
                _quote(label)
    return layout


def _mm(steps):
    return f"{steps * 1.27:.4f}".rstrip("0").rstrip(".") if steps else "0"


def _xy(x, y):
    return _mm(x) + " " + _mm(y)


def _property(label, value, x, y, *, visible=False, size=1.27):
    hidden = "" if visible else "(hide yes)"
    text = _quote(value) if value else '""'
    return (
        f'(property "{label}" {text}(at {_xy(x, y)} 0)(effects(font(size {size} {size})){hidden}))'
    )


def _props(ref, data, x, y, top, bottom):
    # A long exact ordering code still fits a narrow passive component cell.
    size = min(1.22, round(38 / max(len(data["mpn"]), 1), 3))
    return "".join(
        (
            _property("Reference", ref, x, top, visible=True, size=1.5),
            _property("Value", data["mpn"], x, bottom, visible=True, size=size),
            _property("Footprint", data["footprint"], x, y),
            _property("Datasheet", "", x, y),
            _property("Description", "", x, y),
            _property("MPN", data["mpn"], x, y),
        )
    )


def _shape(kind, points):
    return f"({kind}{points}(stroke(width 0.28)(type default))(fill(type none)))"


def _rect(x, y):
    return _shape("rectangle", f"(start {_xy(-x, y)})(end {_xy(x, -y)})")


def _line(x1, y1, x2, y2):
    return _shape("polyline", f"(pts(xy {_xy(x1, y1)})(xy {_xy(x2, y2)}))")


def _drawing(ref, count):
    # The y axis of a library symbol points upwards. Store connection points
    # in physical pin-number order even when symbols group pins by function.
    if ref.startswith("C"):
        body = _line(-0.6, -1.65, -0.6, 1.65) + _line(0.6, -1.65, 0.6, 1.65)
        return body, [(-5, 0, 4.4), (5, 0, 4.4)], 3.6
    if ref.startswith("R"):
        return _rect(2.5, 0.95), [(-5, 0, 2.5), (5, 0, 2.5)], 3.1
    if ref.startswith("J"):
        side = 1 if ref == "J1" else -1
        h = 2 * count
        body = _rect(2.5, h)
        pins = []
        for i in range(count):
            y = h - 2 - 4 * i
            body += _shape("circle", f"(center {_xy(0, y)})(radius {_mm(0.68)})")
            body += _line(0.68 * side, y, 2.5 * side, y)
            pins.append((6 * side, y, 3.5))
        return body, pins, h + 2.5
    if ref == "U1":
        return _rect(10, 6.5), [(-14, 4, 4), (-14, -4, 4), (-14, 0, 4), (14, -4, 4), (14, 4, 4)], 9
    # ADC pins 4..7 and reference ground face the sensor. VDD, address,
    # alert, data and clock face the host. Names come from the selected MPN.
    left = (4, 5, 6, 7, 3)
    right = (8, 1, 2, 9, 10)
    by_number = {
        number: (x, 8 - 4 * i, 4)
        for x, side in ((-17, left), (17, right))
        for i, number in enumerate(side)
    }
    return _rect(13, 10.5), [by_number[i] for i in range(1, 11)], 13


def _type(ref, number, net):
    if net is None:
        return "passive"
    if ref == "J1" and net == "VIN":
        return "power_out"
    if ref == "J3" and net in ("SDA", "SCL"):
        return "bidirectional"
    if ref == "U1":
        return {1: "input", 3: "input", 5: "power_out"}.get(number, "passive")
    if ref == "U2":
        return {2: "open_collector", 3: "passive", 8: "input", 9: "bidirectional"}.get(
            number, "input"
        )
    return "passive"


def _definition(ref, data, name, graphic, embedded):
    body, pins, offset = graphic
    pin_text = []
    for n, (x, y, length) in enumerate(pins, 1):
        label = _quote(data["pins"][n - 1])
        role = _type(ref, n, data["nets"][n - 1])
        pin_text.append(
            f"(pin {role} line(at {_xy(x, y)} {0 if x < 0 else 180})(length {_mm(length)})"
            f"(name {label}(effects(font(size 1.1 1.1))))"
            f'(number "{n}"(effects(font(size 1 1)))))'
        )
    hide_nums = "(pin_numbers(hide yes))" if ref[0] in "CR" else ""
    pin_names = (
        "(pin_names(offset 0.9))" if ref.startswith("U") else "(pin_names(offset 0)(hide yes))"
    )
    identity = ("Dock:" if embedded else "") + name
    return (
        f'(symbol "{identity}"{hide_nums}{pin_names}{_FLAGS}'
        f"{_props(ref[0], data, 0, 0, offset, -offset)}"
        f'(symbol "{name}_0_1"{body})'
        f'(symbol "{name}_1_1"{"".join(pin_text)})(embedded_fonts no))'
    )


def _objects(parts, embedded):
    for ref, (x, y, count, kind) in _layout(parts).items():
        data = parts[ref]
        name = kind + "_" + ref
        graphic = _drawing(ref, count)
        yield ref, x, y, name, graphic, _definition(ref, data, name, graphic, embedded)


def library(parts: dict) -> str:
    content = ['(kicad_symbol_lib(version 20241209)(generator "copperloop")']
    content.extend(item[-1] for item in _objects(parts, False))
    return "\n".join([*content, ")", ""])


def _instance(ref, data, name, x, y, graphic):
    _, pins, offset = graphic
    linked = "".join(f'(pin "{i}"(uuid "{_id("pin", ref, i)}"))' for i in range(1, len(pins) + 1))
    return (
        f'(symbol(lib_id "Dock:{name}")(at {_xy(x, y)} 0)(unit 1){_FLAGS}(dnp no)'
        f'(uuid "{uid(ref)}"){_props(ref, data, x, y, y - offset, y + offset)}{linked}'
        f'(instances(project "dock"(path "/{ROOT}"(reference "{ref}")(unit 1)))))'
    )


def _connections(ref, data, x, y, graphic):
    for n, ((dx, dy, _), net) in enumerate(zip(graphic[1], data["nets"], strict=True), 1):
        pin = _xy(x + dx, y - dy)
        if net is None:
            yield f'(no_connect(at {pin})(uuid "{_id("nc", ref, n)}"))'
            continue
        side = 1 if dx > 0 else -1
        end = _xy(x + dx + 3 * side, y - dy)
        angle, align = (0, "left") if side > 0 else (180, "right")
        yield (
            f"(wire(pts(xy {pin})(xy {end}))(stroke(width 0)(type default))"
            f'(uuid "{_id("wire", ref, n)}"))'
        )
        yield (
            f"(global_label {_quote(net)}(shape passive)(at {end} {angle})"
            f"(effects(font(size 1.12 1.12))(justify {align}))"
            f'(uuid "{_id("label", ref, n)}")'
            f'(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {end} {angle})'
            f"(effects(font(size 1.12 1.12))(justify {align})(hide yes))))"
        )


def _note(x, y, message, size, bold=False):
    style = "(bold yes)" if bold else ""
    ink = "16 82 94 1" if bold else "63 79 95 1"
    return (
        f"(text {_quote(message)}(exclude_from_sim no)(at {_xy(x, y)} 0)"
        f"(effects(font(size {size} {size}){style}(color {ink}))(justify left bottom))"
        f'(uuid "{_id("caption", x, y)}"))'
    )


def _rule(x, y, right):
    return (
        f"(polyline(pts(xy {_xy(x, y)})(xy {_xy(right, y)}))"
        f"(stroke(width 0.3)(type default)(color 55 130 134 1))(fill(type none))"
        f'(uuid "{_id("rule", x, y)}"))'
    )


def render(parts: dict) -> str:
    """Render a KiCad 9 root sheet. nets[i] and pins[i] refer to pad i + 1."""
    devices = list(_objects(parts, True))
    out = [
        f'(kicad_sch {_VERSION}(uuid "{ROOT}")(paper "A4")',
        '(title_block(title "Low-voltage pen dock")(rev "01")(company "CopperLoop")'
        '(comment 1 "Four layers    /    50 x 24 mm"))',
        "(lib_symbols",
        *(item[-1] for item in devices),
        ")",
        _note(14, 18, "PEN DOCK", 3.25, True),
        _note(144, 17, "COPPERLOOP    /    LOW-VOLTAGE INTERFACE", 1.55),
        _rule(14, 21, 219),
        _note(14, 29, "01    Input and regulation", 1.95, True),
        _note(167, 29, "02    Pen contacts", 1.95, True),
        _rule(14, 31, 160),
        _rule(167, 31, 219),
        _note(184, 77, "R1 senses the return", 1.32),
        _note(184, 81, "current from J2.", 1.32),
        _note(14, 93, "03    Current measurement", 1.95, True),
        _note(106, 93, "04    I2C interface", 1.95, True),
        _rule(14, 95, 99),
        _rule(106, 95, 219),
        _note(
            14, 139, "Read SENSE relative to GND. The two bus lines have separate pull-ups.", 1.35
        ),
    ]
    if (
        {ref for ref in parts if ref.startswith("C")} == {"C1", "C2", "C3", "C4", "C5"}
        and all(parts[f"C{i}"]["mpn"] == "CL31A226KPHNNNE" for i in range(1, 5))
        and parts["C5"]["mpn"] == "CL10A105KO8NNNC"
        and parts["R1"]["mpn"] == "WSL0805R2000FEA"
        and parts["R2"]["mpn"] == parts["R3"]["mpn"] == "1206W4F4701T5E"
    ):
        out.extend(
            [
                _note(
                    14,
                    144,
                    "C1-C4   22 uF    /    C5   1 uF    /    R1   0.2 ohm    /    R2, R3   4.7 kohm",
                    1.35,
                ),
            ]
        )
    for ref, x, y, name, graphic, _ in devices:
        data = parts[ref]
        out.append(_instance(ref, data, name, x, y, graphic))
        out.extend(_connections(ref, data, x, y, graphic))
    return "\n".join(
        [*out, '(sheet_instances(path "/"(page "1")))', "(embedded_fonts no)", ")", ""]
    )
