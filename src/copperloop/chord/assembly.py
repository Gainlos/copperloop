"""A synthetic two-layer through-hole control panel. Grid pitch 1.27 mm."""

from uuid import NAMESPACE_URL, uuid5

from ..blind.workorder import canonical
from ..transferlab.contract import need
from . import matrix

PATHS = dict(pcb="chord.kicad_pcb", schematic="chord.kicad_sch", project="chord.kicad_pro")
LANDS = {"KEYBUS_1x06": "Header_1x06", "SW_NO": "Key", "SIGNAL_DIODE": "Diode"}
STEP = 1270
# Pad locations relative to pad 1 in grid units.
SPANS = {"Header_1x06": tuple(range(0, 12, 2)), "Key": (0, 4), "Diode": (0, 6)}
HEADER = ["R0", "R1", "R2", "C0", "C1", "C2"]


def plan(slots, diodes):
    matrix._check_board(slots, diodes)
    pins = {"J1": HEADER.copy()}
    values = {"J1": "KEYBUS_1x06"}
    origin = {"J1": (6, 5)}
    nets = {k: [] for k in HEADER}
    for key, (slot, direction) in enumerate(zip(slots, diodes, strict=True)):
        x, y = 18 + 22 * (key % 3), 18 + 16 * (key // 3)
        sw = f"SW{key + 1}"
        row, col = f"R{slot // 3}", f"C{slot % 3}"
        link = f"D{key}"
        pins[sw] = [row, link if direction else col]
        values[sw] = "SW_NO"
        origin[sw] = (x - 2, y)
        if direction:
            # Pin one is the cathode. It is physically nearest to SW pin 2.
            ref = f"D{key + 1}"
            pins[ref] = [link, col] if direction == 1 else [col, link]
            values[ref] = "SIGNAL_DIODE"
            origin[ref] = (x + 4, y)
            nets[link] = []
    for ref, tags in pins.items():
        x, y = origin[ref]
        for delta, tag in zip(SPANS[LANDS[values[ref]]], tags, strict=True):
            nets[tag].append([x + delta, y])
    return pins, values, origin, nets


def uid(*tokens):
    return str(uuid5(NAMESPACE_URL, "copperloop/chord/" + "/".join(map(str, tokens))))


def mm(units):
    return f"{units * STEP / 1000:g}"


def xy(x, y):
    return f"{65 + x * 1.27:.2f} {53 + y * 1.27:.2f}"


def text(rows):
    return ("\n".join(rows) + "\n").encode("ascii")


def footprint(kind, ref=None, value=None, pins=None, where=None):
    from . import symbols

    def key(label):
        return f'(uuid "{uid(ref, label)}")' if ref else ""

    span = SPANS[kind][-1]
    center = mm(span / 2)
    width = span * 1.27
    height = 3.15 if kind == "Key" else 1.3
    if ref:
        ident = f'{key("body")}(at {xy(*where)})(path "/{symbols.uid(ref)}")'
    else:
        ident = '(version 20260206)(generator "copperloop")'
    pieces = [f'(footprint "{"Chord:" if ref else ""}{kind}" {ident}(layer "F.Cu")']
    for field, label, y, layer in (
        ("Reference", ref or "REF**", -height - 1.2, "F.SilkS"),
        ("Value", value or kind, height + 1.2, "F.Fab"),
        ("Datasheet", "", 0, "F.Fab"),
        ("Description", "", 0, "F.Fab"),
    ):
        hide = "" if field == "Reference" else "(hide yes)"
        pieces.append(
            f'(property "{field}" "{label}" (at {center} {y:g})(layer "{layer}"){hide}{key(field)}(effects(font(size 0.85 0.85)(thickness 0.13))))'
        )
    pieces.append("(attr through_hole)")
    for layer, a, b, stroke in (
        ("F.CrtYd", 1.24, height + 0.22, 0.05),
        ("F.Fab", 1.1, height, 0.1),
        ("F.SilkS", 1.13, height, 0.12),
    ):
        pieces.append(
            f'(fp_rect(start {-a} {-b:g})(end {width + a:g} {b:g})(stroke(width {stroke})(type default))(fill no)(layer "{layer}"){key(layer)})'
        )
    if kind in ("Header_1x06", "Diode"):
        # Pin-one marker. For the axial part the band is at K.
        side = 1.55 if kind == "Diode" else -1.58
        pieces.append(
            f'(fp_line(start {side} -1.1)(end {side} 1.1)(stroke(width 0.32)(type default))(layer "F.SilkS"){key("pin1")})'
        )
    for n, delta in enumerate(SPANS[kind], 1):
        net = f'(net "/{pins[n - 1]}")' if ref else ""
        pieces.append(
            f'(pad "{n}" thru_hole circle (at {mm(delta)} 0)(size 1.8 1.8)(drill 0.9)(layers "*.Cu" "*.Mask"){net}{key(n)})'
        )
    return text([*pieces, ")"])


def project():
    rules = dict(
        min_clearance=0.25,
        min_track_width=0.30,
        min_copper_edge_clearance=0.5,
        min_hole_clearance=0.25,
    )
    level = dict(name="Default", clearance=0.25, track_width=0.30, via_diameter=0.8, via_drill=0.4)
    return canonical(
        dict(
            meta=dict(filename=PATHS["project"], version=3),
            board=dict(design_settings=dict(rules=rules)),
            net_settings=dict(classes=[level], meta=dict(version=4)),
        )
    )


def bom(values):
    return text(
        ["reference,value,footprint,quantity"]
        + [f"{ref},{v},Chord:{LANDS[v]},1" for ref, v in sorted(values.items())]
    )


def silk(label, x, y, size=1):
    return f'(gr_text "{label}" (at {xy(x, y)})(layer "F.SilkS")(uuid "{uid("label", label)}")(effects(font(size {size} {size})(thickness 0.14))))'


def validate(wires, nets):
    need(type(wires) is dict and set(wires) == {"tracks", "vias"}, "wiring")
    for part, n, maximum in (("tracks", 6, 600), ("vias", 3, 90)):
        items = wires[part]
        need(type(items) is list and len(items) <= maximum, "wire_count")
        for item in items:
            need(
                type(item) is list and len(item) == n and type(item[0]) is str and item[0] in nets,
                "wire_net",
            )
            if part == "tracks":
                need(
                    item[1] in ("F.Cu", "B.Cu") and ((item[2] == item[4]) != (item[3] == item[5])),
                    "wire_axis",
                )
            for k, num in enumerate(item[2 if part == "tracks" else 1 :]):
                need(type(num) is int and 0 < num < (76, 60)[k % 2], "wire_coordinate")


def board(pins, values, origin, wires):
    rows = [
        """(kicad_pcb (version 20260206)(generator "copperloop")
(general (thickness 1.6))(paper "A4")
(layers (0 "F.Cu" signal)(2 "B.Cu" signal)
(5 "F.SilkS" user "F.Silkscreen")(7 "B.SilkS" user "B.Silkscreen")
(1 "F.Mask" user)(3 "B.Mask" user)(25 "Edge.Cuts" user)(27 "Margin" user)
(31 "F.CrtYd" user "F.Courtyard")(29 "B.CrtYd" user "B.Courtyard")
(35 "F.Fab" user)(33 "B.Fab" user))
(setup (pad_to_mask_clearance 0))""",
        f'(gr_rect(start {xy(0, 0)})(end {xy(76, 60)})(stroke(width 0.05)(type default))(fill no)(layer "Edge.Cuts")(uuid "{uid("outline")}"))',
        silk("CHORD   /   09", 59, 5, 2),
        silk("C O P P E R L O O P       +       MATRIX  3 x 3", 38, 57),
    ]
    rows.extend(silk(tag, 6 + 2 * i, 7.5, 0.8) for i, tag in enumerate(HEADER))
    for i in range(9):
        rows.append(silk("K" + str(i), 18 + 22 * (i % 3), 22 + 16 * (i // 3), 1.3))
    rows.extend(footprint(LANDS[v], r, v, pins[r], origin[r]).decode() for r, v in values.items())
    for i, (tag, layer, x, y, a, b) in enumerate(wires["tracks"]):
        rows.append(
            f'(segment(start {xy(x, y)})(end {xy(a, b)})(width 0.3)(layer "{layer}")(net "/{tag}")(uuid "{uid("trace", i)}"))'
        )
    for i, (tag, x, y) in enumerate(wires["vias"]):
        rows.append(
            f'(via(at {xy(x, y)})(size 0.8)(drill 0.4)(layers "F.Cu" "B.Cu")(net "/{tag}")(uuid "{uid("via", i)}"))'
        )
    return text([*rows, ")"])


def emit(slots, diodes, wires):
    from . import symbols

    pins, values, origin, nets = plan(slots, diodes)
    validate(wires, nets)
    return {
        **symbols.emit(pins, values),
        PATHS["pcb"]: board(pins, values, origin, wires),
        PATHS["project"]: project(),
        "bom.csv": bom(values),
        "fp-lib-table": b'(fp_lib_table (version 7) (lib (name "Chord") (type "KiCad") (uri "${KIPRJMOD}/Chord.pretty") (options "") (descr "")))\n',
        **{f"Chord.pretty/{kind}.kicad_mod": footprint(kind) for kind in LANDS.values()},
    }
