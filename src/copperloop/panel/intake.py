"""In-memory inverse for the controlled Chord export, before any native tooling.

Only constrained pad labels, integer grid coordinates and decoder constants
are recovered. Every byte, including the static PCB records skipped below,
must equal a fresh local emission. No submitted path or code is evaluated.
"""

import re

from copperloop.chord import assembly, decoder

_PCB = "chord.kicad_pcb"
_LIMITS = {
    _PCB: 131072,
    "chord.kicad_sch": 40960,
    "chord.kicad_pro": 2048,
    "Chord.kicad_sym": 8192,
    "sym-lib-table": 512,
    "fp-lib-table": 512,
    "bom.csv": 1024,
    "Chord.pretty/Header_1x06.kicad_mod": 2048,
    "Chord.pretty/Key.kicad_mod": 2048,
    "Chord.pretty/Diode.kicad_mod": 2048,
    decoder.FILE: 8191,
}
_HEADER = ["R0", "R1", "R2", "C0", "C1", "C2"]
_COMPONENTS = {
    "Header_1x06": ("KEYBUS_1x06", (b"0", b"2.54", b"5.08", b"7.62", b"10.16", b"12.7")),
    "Key": ("SW_NO", (b"0", b"5.08")),
    "Diode": ("SIGNAL_DIODE", (b"0", b"7.62")),
}

# ASCII full-line forms only. UUID identity and fixed graphics are checked by
# complete reconstruction, not by treating arbitrary nested lists as KiCad.
_ID = rb"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_UUID = rb'\(uuid "' + _ID + rb'"\)'
_XY = rb"([0-9]{2,3}\.[0-9]{2}) ([0-9]{2,3}\.[0-9]{2})"
_NET = rb'\(net "/([RC][0-2]|D[0-8])"\)'
_FOOT = re.compile(
    rb'\(footprint "Chord:(Header_1x06|Key|Diode)" '
    + _UUID
    + rb"\(at "
    + _XY
    + rb'\)\(path "/'
    + _ID
    + rb'"\)\(layer "F\.Cu"\)'
)
_PAD = re.compile(
    rb'\(pad "([1-6])" thru_hole circle \(at ([0-9]{1,2}(?:\.[0-9]{1,2})?) 0\)'
    rb'\(size 1\.8 1\.8\)\(drill 0\.9\)\(layers "\*\.Cu" "\*\.Mask"\)' + _NET + _UUID + rb"\)"
)
_TRACK = re.compile(
    rb"\(segment\(start "
    + _XY
    + rb"\)\(end "
    + _XY
    + rb'\)\(width 0\.3\)\(layer "([FB]\.Cu)"\)'
    + _NET
    + _UUID
    + rb"\)"
)
_VIA = re.compile(
    rb"\(via\(at " + _XY + rb"\)\(size 0\.8\)\(drill 0\.4\)"
    rb'\(layers "F\.Cu" "B\.Cu"\)' + _NET + _UUID + rb"\)"
)


def _require(ok, code):
    if not ok:
        raise ValueError(code)


def _match(pattern, row):
    match = pattern.fullmatch(row)
    _require(match is not None, "pcb_record")
    return match.groups()


def _grid(x, y):
    # The template prints hundredths of mm. Avoid float rounding and tolerance.
    col, dx = divmod(int(x.replace(b".", b"")) - 6500, 127)
    row, dy = divmod(int(y.replace(b".", b"")) - 5300, 127)
    _require(dx == dy == 0 and 0 < col < 76 and 0 < row < 60, "coordinate")
    return col, row


def _component(rows, kind, ref, position):
    actual, x, y = _match(_FOOT, next(rows))
    _require(actual.decode() == kind and _grid(x, y) == position, "component")
    value, offsets = _COMPONENTS[kind]
    for field, label in (
        ("Reference", ref),
        ("Value", value),
        ("Datasheet", ""),
        ("Description", ""),
    ):
        prefix = f'(property "{field}" "{label}" (at '.encode("ascii")
        _require(next(rows).startswith(prefix), "property")
    _require(next(rows) == b"(attr through_hole)", "component")
    for _ in range(3):
        _require(next(rows).startswith(b"(fp_rect("), "outline")
    if kind != "Key":
        _require(next(rows).startswith(b"(fp_line("), "pin_marker")
    tags = []
    for pin, distance in enumerate(offsets, 1):
        number, offset, tag = _match(_PAD, next(rows))
        _require(int(number) == pin and offset == distance, "pad_identity")
        tags.append(tag.decode())
    _require(next(rows) == b")" and next(rows) == b"", "component_end")
    return tags


def _wires(rows, nets):
    tracks, vias = [], []
    for line in rows:
        if line.startswith(b"(segment"):
            _require(not vias and len(tracks) < 600, "track_order")
            x, y, u, v, layer, tag = _match(_TRACK, line)
            a, b = _grid(x, y)
            c, d = _grid(u, v)
            _require((a == c) != (b == d), "track_axis")
            _require(tag.decode() in nets, "wire_net")
            tracks.append([tag.decode(), layer.decode(), a, b, c, d])
        else:
            _require(len(vias) < 90, "via_count")
            x, y, tag = _match(_VIA, line)
            _require(tag.decode() in nets, "wire_net")
            vias.append([tag.decode(), *_grid(x, y)])
    return dict(tracks=tracks, vias=vias)


def _recover(raw):
    _require(raw.isascii() and raw.count(b"\n") <= 880, "pcb_size")
    lines = raw.split(b"\n")
    _require(len(lines) >= 163 and all(len(v) <= 256 for v in lines), "pcb_lines")
    _require(lines[-2:] == [b")", b""], "pcb_end")
    # The first 26 records are fixed header, outline and silk. These do not
    # describe connectivity and are authenticated only by exact re-emission.
    rows = iter(lines[26:-2])
    pins = _component(rows, "Header_1x06", "J1", (6, 5))
    _require(pins == _HEADER, "connector")
    nets = set(pins)
    slots, diodes = [], []
    for k in range(9):
        x, y = 18 + 22 * (k % 3), 18 + 16 * (k // 3)
        row, col = _component(rows, "Key", f"SW{k + 1}", (x - 2, y))
        direction = 0
        if col.startswith("D"):
            _require(col == f"D{k}" and len(nets) < 8, "link")
            nets.add(col)
            # Diode pad 1 is the cathode, pad 2 the anode. Derive the sign
            # from their actual net labels, never the BOM or an annotation.
            cathode, anode = _component(rows, "Diode", f"D{k + 1}", (x + 4, y))
            if cathode == col:
                direction, col = 1, anode
            else:
                _require(anode == col, "polarity")
                direction, col = -1, cathode
        _require(row[0] == "R" and col[0] == "C", "matrix_net")
        slots.append(3 * int(row[1]) + int(col[1]))
        diodes.append(direction)
    _require(sorted(slots) == list(range(9)), "matrix_slots")
    return slots, diodes, _wires(rows, nets)


def read(files: dict[str, bytes]) -> dict:
    """Return a normalized submission or raise ValueError with a fixed code.

    Exact template equivalence permits disconnected wires, incorrect decoder
    tables and reversed diodes. Functional and physical checks are separate.
    """
    _require(type(files) is dict and len(files) == len(_LIMITS), "file_set")
    snapshot = files.copy()
    for name, raw in snapshot.items():
        _require(type(name) is str and len(name) <= 48 and name in _LIMITS, "file_set")
        _require(type(raw) is bytes and 0 < len(raw) <= _LIMITS[name], "file_size")
    try:
        slots, diodes, wires = _recover(snapshot[_PCB])
    except StopIteration:
        raise ValueError("incomplete_pcb") from None
    # decoder.read scans only constants and requires exact decoder.emit(table).
    table = decoder.read(snapshot[decoder.FILE])
    expected = assembly.emit(slots, diodes, wires)
    expected[decoder.FILE] = decoder.emit(table)
    _require(expected == snapshot, "noncanonical_delivery")
    return dict(slots=slots, diodes=diodes, wires=wires, table=table)
