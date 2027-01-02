"""Editable KiCad 10 sheet and local symbols for a nine-key scanned matrix."""

from uuid import NAMESPACE_URL, uuid5

_ROWS = ("R0", "R1", "R2")
_COLUMNS = ("C0", "C1", "C2")
_LINKS = tuple(f"D{i}" for i in range(9))
_SWITCHES = tuple(f"SW{i}" for i in range(1, 10))
_DIODES = tuple(f"D{i}" for i in range(1, 10))
_HEADER = "KEYBUS_1x06"
_SWITCH = "SW_NO"
_DIODE = "SIGNAL_DIODE"
_LANDS = {_HEADER: "Header_1x06", _SWITCH: "Key", _DIODE: "Diode"}
_FLAGS = "(exclude_from_sim no)(in_bom yes)(on_board yes)"
_VERSION = '(version 20251024)(generator "copperloop")'


def _id(*parts):
    key = "/".join(map(str, parts))
    return str(uuid5(NAMESPACE_URL, "https://github.com/Gainlos/copperloop/chord/1/" + key))


def root() -> str:
    return _id("sheet")


def uid(ref: str) -> str:
    """The symbol UUID, also used by the PCB as its '/<uuid>' footprint path."""
    return _id("symbol", ref)


def _resolve(pins, values):
    if type(pins) is not dict or type(values) is not dict or pins.keys() != values.keys():
        raise ValueError("inconsistent references")
    extra = set(pins) - {"J1", *_SWITCHES}
    if len(extra) > 2 or not extra.issubset(_DIODES) or len(pins) != 10 + len(extra):
        raise ValueError("expected J1, SW1..SW9 and at most two D1..D9")
    for ref, nets in pins.items():
        kind = _HEADER if ref == "J1" else _SWITCH if ref in _SWITCHES else _DIODE
        if type(ref) is not str or type(values[ref]) is not str or values[ref] != kind:
            raise ValueError("invalid part value")
        if (
            type(nets) is not list
            or len(nets) != (6 if ref == "J1" else 2)
            or any(type(net) is not str for net in nets)
        ):
            raise ValueError("invalid pin list")
    if set(pins["J1"]) != set(_ROWS + _COLUMNS):
        raise ValueError("J1 must expose all six scan signals")

    # Identify series diodes by their electrical link, not their designator.
    series = {}
    for ref in sorted(extra):
        k, a = pins[ref]
        if k in _LINKS and a in _COLUMNS:
            link, column, angle = k, a, 0
        elif a in _LINKS and k in _COLUMNS:
            link, column, angle = a, k, 180
        else:
            raise ValueError("each diode connects one switch node to one column")
        if link in series:
            raise ValueError("series node reused")
        series[link] = (ref, column, angle)

    cells = {}
    for ref in _SWITCHES:
        row, link = pins[ref]
        diode, column, angle = series.pop(link, (None, link, 0))
        if row not in _ROWS or column not in _COLUMNS or (row, column) in cells:
            raise ValueError("expected one switch per row and column intersection")
        cells[row, column] = (ref, diode, angle)
    if series:
        raise ValueError("unused series diode")
    return cells


# All anchors and connections lie on a 50 mil editing grid.
def _length(n):
    return f"{1.27 * n:.5f}".rstrip("0").rstrip(".") if n else "0"


def _xy(x, y):
    return f"{_length(x)} {_length(y)}"


def _prop(name, value, x=0, y=0, *, size=1.27, hide=False):
    hidden = "(hide yes)" if hide else ""
    return (
        f'(property "{name}" "{value}" (at {_xy(x, y)} 0)'
        f"(effects(font(size {size} {size})){hidden}))"
    )


def _properties(ref, kind, x, y, above, below):
    return "".join(
        (
            _prop("Reference", ref, x, y - above, size=1.5),
            _prop("Value", kind, x, y + below, size=1.1),
            _prop("Footprint", "Chord:" + _LANDS[kind], x, y, hide=True),
            _prop("Datasheet", "", x, y, hide=True),
            _prop("Description", "", x, y, hide=True),
        )
    )


def _shape(name, coords, stroke=0.27):
    return f"({name} {coords}(stroke(width {stroke})(type default))(fill(type none)))"


def _line(*points, stroke=0.27):
    vertices = "".join(f"(xy {_xy(x, y)})" for x, y in points)
    return _shape("polyline", f"(pts {vertices})", stroke)


def _box(x1, y1, x2, y2):
    return _shape("rectangle", f"(start {_xy(x1, y1)})(end {_xy(x2, y2)})")


def _symbol(kind, embedded):
    # Symbol-local Y points up. The default diode has its cathode on the left.
    if kind == _HEADER:
        prefix = "J"
        body = [_box(-3, 12, 3, -12)]
        pins = []
        for y in range(10, -11, -4):
            body += [_box(-1, y + 0.55, 0.1, y - 0.55), _line((0.1, y), (3, y))]
            pins.append(("~", 9, y, 180, 6))
    elif kind == _SWITCH:
        prefix = "SW"
        body = [
            _shape("circle", f"(center {_xy(x, 0)})(radius {_length(0.4)})") for x in (-1.6, 1.6)
        ]
        body += [_line((-2, 1.1), (2, 1.1)), _line((0, 1.1), (0, 2.4))]
        pins = [("~", -5, 0, 0, 3), ("~", 5, 0, 180, 3)]
    else:
        prefix = "D"
        body = [
            _line((-1.1, 1.2), (-1.1, -1.2), stroke=0.36),
            _line((1.1, 1.2), (-1.1, 0), (1.1, -1.2), (1.1, 1.2)),
            _line((-1.1, 0), (1.1, 0)),
        ]
        pins = [("K", -4, 0, 0, 2.9), ("A", 4, 0, 180, 2.9)]
    pin_shapes = []
    for i, (name, x, y, angle, length) in enumerate(pins, 1):
        pin_shapes.append(
            f"(pin passive line(at {_xy(x, y)} {angle})(length {_length(length)})"
            f'(name "{name}"(effects(font(size 1.1 1.1))))'
            f'(number "{i}"(effects(font(size 1.0 1.0)))))'
        )
    namespace = "Chord:" if embedded else ""
    # Default library field positions use positive Y above the body.
    span = 15 if kind == _HEADER else 5
    fields = _properties(prefix, kind, 0, 0, -span, -span)
    return (
        f'(symbol "{namespace}{kind}"(pin_names(offset 0)(hide yes)){_FLAGS}'
        f'{fields}(symbol "{kind}_0_1"{"".join(body)})'
        f'(symbol "{kind}_1_1"{"".join(pin_shapes)})(embedded_fonts no))'
    )


def _instance(ref, kind, x, y, angle=0):
    count, above, below = (6, 15, 15) if kind == _HEADER else (2, 5, 3)
    fields = _properties(ref, kind, x, y, above, below)
    pins = "".join(f'(pin "{n}"(uuid "{_id("pin", ref, n)}"))' for n in range(1, count + 1))
    return (
        f'(symbol(lib_id "Chord:{kind}")(at {_xy(x, y)} {angle})(unit 1)'
        f'{_FLAGS}(dnp no)(uuid "{uid(ref)}"){fields}{pins}'
        f'(instances(project "chord"(path "/{root()}"(reference "{ref}")(unit 1)))))'
    )


def _wire(x1, y1, x2, y2):
    return (
        f"(wire(pts(xy {_xy(x1, y1)})(xy {_xy(x2, y2)}))(stroke(width 0.2)(type default))"
        f'(uuid "{_id("wire", x1, y1, x2, y2)}"))'
    )


def _dot(x, y):
    return (
        f'(junction(at {_xy(x, y)})(diameter 1.0)(color 0 0 0 0)(uuid "{_id("junction", x, y)}"))'
    )


def _label(name, x, y):
    return (
        f'(label "{name}"(at {_xy(x, y)} 0)'
        f"(effects(font(size 1.4 1.4))(justify left bottom))"
        f'(uuid "{_id("label", name, x, y)}"))'
    )


def _note(x, y, text, size=1.4, bold=False):
    weight = "(bold yes)" if bold else ""
    return (
        f'(text "{text}"(exclude_from_sim no)(at {_xy(x, y)} 0)'
        f"(effects(font(size {size} {size}){weight})(justify left bottom))"
        f'(uuid "{_id("note", x, y)}"))'
    )


def _bytes(lines):
    return ("\n".join(lines) + "\n").encode("ascii")


def emit(pins: dict[str, list[str]], values: dict[str, str]) -> dict[str, bytes]:
    """Generate a one-sheet drawing. Local labels export as /R0, /C0, /D0, etc."""
    cells = _resolve(pins, values)
    lines = [
        f'(kicad_sch{_VERSION}(uuid "{root()}")(paper "A4")',
        '(title_block(title "Chord   /   Nine-key matrix")(rev "1")(company "CopperLoop"))',
        "(lib_symbols",
        *(_symbol(kind, True) for kind in _LANDS if kind in values.values()),
        ")",
        _note(16, 18, "CHORD    /    Nine-key matrix", 2.9, True),
        _note(16, 24, "Three rows, three columns    /    Normally open contacts", 1.6),
        _note(16, 36, "01    Scan interface", 1.9, True),
        _note(61, 36, "02    Switch matrix", 1.9, True),
        _instance("J1", _HEADER, 26, 64),
    ]
    for n, net in enumerate(pins["J1"]):
        y = 54 + n * 4
        lines += [_wire(35, y, 46, y), _label(net, 46, y)]

    # Three unbroken vertical buses. Crossing a horizontal row without a dot
    # does not join nets. Every connected T is split explicitly at its junction.
    for c, column in enumerate(_COLUMNS):
        bus = 112 + 46 * c
        lines += [_label(column, bus, 36), _wire(bus, 36, bus, 57)]
        for y in (57, 85):
            lines += [_dot(bus, y), _wire(bus, y, bus, y + 28)]

    diodes = []
    for r, row in enumerate(_ROWS):
        rail = 44 + 28 * r
        y = rail + 13
        lines += [_label(row, 61, rail), _wire(61, rail, 72, rail)]
        for c, column in enumerate(_COLUMNS):
            ref, diode, angle = cells[row, column]
            x = 82 + 46 * c
            tap, bus = x - 10, x + 30
            if c < 2:
                lines += [_dot(tap, rail), _wire(tap, rail, tap + 46, rail)]
            lines += [
                _wire(tap, rail, tap, y),
                _wire(tap, y, x - 5, y),
                _instance(ref, _SWITCH, x, y),
            ]
            if diode is None:
                lines.append(_wire(x + 5, y, bus, y))
            else:
                lines += [
                    _wire(x + 5, y, x + 10, y),
                    _label(pins[ref][1], x + 10, y),
                    _wire(x + 10, y, x + 16, y),
                    _instance(diode, _DIODE, x + 20, y, angle),
                    _wire(x + 24, y, bus, y),
                ]
                cathode, anode = pins[diode]
                diodes.append(f"{diode}     {anode} (A)   ->   {cathode} (K)     /     {ref}")

    lines += [
        _note(16, 90, "Rows   /   R0 to R2", 1.6, True),
        _note(16, 95, "Drive one row low."),
        _note(16, 100, "Float the other two rows."),
        _note(16, 109, "Columns   /   C0 to C2", 1.6, True),
        _note(16, 114, "Pull up at the host."),
        _note(16, 119, "Read low as active."),
        _note(16, 132, "03    Series diodes", 1.9, True),
    ]
    for i, note in enumerate(sorted(diodes) or ["No series diodes fitted."]):
        lines.append(_note(16, 138 + 5 * i, note))
    lines += [
        _note(61, 132, "04    Pin convention", 1.9, True),
        _note(61, 138, "SW pin 1 connects to its row."),
        _note(61, 143, "D pin 1 is K. Pin 2 is A."),
        '(sheet_instances(path "/"(page "1")))',
        ")",
    ]
    return {
        "chord.kicad_sch": _bytes(lines),
        "Chord.kicad_sym": _bytes(
            [f"(kicad_symbol_lib{_VERSION}", *(_symbol(k, False) for k in _LANDS), ")"]
        ),
        "sym-lib-table": _bytes(
            [
                "(sym_lib_table (version 7)",
                '(lib (name "Chord") (type "KiCad") (uri "${KIPRJMOD}/Chord.kicad_sym") '
                '(options "") (descr "")))',
            ]
        ),
    }
