"""Add an editable, labelled monitor sheet block and an incremental assembly list."""

from . import carrier

_R = {
    v * scale
    for scale in (1, 10, 100)
    for v in (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)
    if v * scale <= 2200
}
_C = {100, 150, 220, 330, 470}
_TYPES = ("R0603", "C0603", "TP15")


def parts(design: list) -> list[dict]:
    """The order of nets follows physical pad numbering, beginning with pad 1."""
    if not (
        type(design) is list
        and len(design) == 5
        and design[0] in ("shunt", "isolated")
        and all(type(v) is int and v in _R for v in design[1:4])
        and type(design[4]) is int
        and design[4] in _C
    ):
        raise ValueError("monitor_design")
    shape, a, b, x, c = design
    node = "M" if shape == "isolated" else "P"
    third = ["M", "P"] if shape == "isolated" else ["P", "GND"]
    return [
        dict(ref=ref, value=value, footprint="Twin:" + kind, nets=nets)
        for ref, value, kind, nets in [
            ("R3", f"{a}k", "R0603", ["A", node]),
            ("R4", f"{b}k", "R0603", ["B", node]),
            ("R5", f"{x}k", "R0603", third),
            ("C1", f"{c}p", "C0603", ["P", "GND"]),
            ("TP1", "ADC", "TP15", ["P"]),
        ]
    ]


def _pin(n, x, y, angle, length):
    effects = f"(effects {carrier.FONT})"
    return (
        f"(pin passive line (at {x} {y} {angle})(length {length})"
        f'(name "~" {effects})(number "{n}" {effects}))'
    )


def _definition(kind, embedded):
    probe = kind == "TP15"
    style = "(stroke(width 0.254)(type default))(fill(type none))"
    if probe:
        graphic = f"(circle(center 0 2.54)(radius 0.762){style})"
        pins = _pin(1, 0, 0, 90, 1.778)
        prefix = "TP"
    else:
        if kind == "C0603":
            graphic = "".join(
                f"(polyline(pts(xy {x} -2.54)(xy {x} 2.54)){style})" for x in (-0.635, 0.635)
            )
            length = 4.445
            prefix = "C"
        else:
            graphic = f"(rectangle(start -2.54 1.016)(end 2.54 -1.016){style})"
            length = 2.54
            prefix = "R"
        pins = _pin(1, -5.08, 0, 0, length) + _pin(2, 5.08, 0, 180, length)
    attrs = [carrier.prop("Reference", prefix, 0, 5.08), carrier.prop("Value", kind, 0, -3.81)]
    attrs.extend(
        carrier.prop(key, "", 0, 0, hidden=True)
        for key in ("Footprint", "Datasheet", "Description")
    )
    return f'''(symbol "{"Twin:" if embedded else ""}{kind}"
  (pin_numbers(hide yes))(pin_names(offset 0)(hide yes))
  (exclude_from_sim no)(in_bom {"no" if probe else "yes"})(on_board yes)
  {" ".join(attrs)}
  (symbol "{kind}_0_1" {graphic})
  (symbol "{kind}_1_1" {pins})
  (embedded_fonts no))'''


def _part(device, x, y, angle=0):
    probe = device["ref"] == "TP1"
    fields = None
    if probe:
        fields = ((x + 5.08, y - 6.35), (x + 5.08, y - 3.81))
    elif angle == 270:
        # KiCad rotates property text with this passive unless counter-rotated.
        fields = ((x + 6.35, y - 1.27, 90), (x + 6.35, y + 1.27, 90))
    return carrier.symbol(
        device["ref"],
        device["value"],
        device["footprint"],
        device["footprint"],
        x,
        y,
        len(device["nets"]),
        angle=angle,
        fields=fields,
        in_bom=not probe,
    )


def _junction(x, y):
    return (
        f"(junction (at {x} {y}) (diameter 0.85)(color 0 0 0 0)"
        f'(uuid "{carrier.uid("twin", "junction", x, y)}"))'
    )


def _block(devices):
    label = carrier.label

    def wire(x, y, u, v):
        # Keep thin nets and their branch points legible in exported drawings.
        return carrier.wire(x, y, u, v).replace("(width 0)", "(width 0.18)")

    ra, rb, rx, cap, tp = devices
    isolated = rx["nets"][0] == "M"
    for n, text, y, size in [
        (1, "ADC monitor", 43.18, 1.778),
        (2, "R3, R4, R5   1%      C1   5%      TP1   bare copper", 113.03, 1.27),
    ]:
        yield (
            f'(text "{text}" (exclude_from_sim no)(at 129.54 {y} 0)'
            f"(effects(font(size {size} {size}))(justify left bottom))"
            f'(uuid "{carrier.uid("twin", "note", n)}"))'
        )
    # Horizontal input resistors join at a single labelled rail. All coordinates
    # are on a 1.27 mm grid. A 270 degree turn puts a passive's pin 1 at the top.
    for part, y in ((ra, 58.42), (rb, 88.9)):
        yield label(part["nets"][0], 139.7, y, 180)
        yield wire(139.7, y, 152.4, y)
        yield _part(part, 157.48, y)
        yield wire(162.56, y, 175.26, y)
        yield wire(175.26, y, 175.26, 73.66)
    yield _junction(175.26, 73.66)
    if isolated:
        yield wire(175.26, 73.66, 182.88, 73.66)
        yield _junction(182.88, 73.66)
        yield wire(182.88, 73.66, 182.88, 66.04)
        yield label("M", 182.88, 66.04)
        yield wire(182.88, 73.66, 193.04, 73.66)
        yield _part(rx, 198.12, 73.66)
        yield wire(203.2, 73.66, 226.06, 73.66)
    else:
        yield wire(175.26, 73.66, 205.74, 73.66)
        yield _junction(205.74, 73.66)
        yield wire(205.74, 73.66, 226.06, 73.66)
        yield wire(205.74, 73.66, 205.74, 83.82)
        yield _part(rx, 205.74, 88.9, 270)
        yield wire(205.74, 93.98, 205.74, 100.33)
        yield wire(205.74, 100.33, 226.06, 100.33)
        yield _junction(226.06, 100.33)
    yield _junction(226.06, 73.66)
    yield wire(226.06, 73.66, 226.06, 83.82)
    yield _part(cap, 226.06, 88.9, 270)
    yield wire(226.06, 93.98, 226.06, 100.33)
    yield wire(226.06, 100.33, 236.22, 100.33)
    yield label("GND", 236.22, 100.33)
    yield wire(226.06, 73.66, 236.22, 73.66)
    yield _part(tp, 236.22, 73.66)
    yield _junction(236.22, 73.66)
    yield wire(236.22, 73.66, 251.46, 73.66)
    yield label("P", 251.46, 73.66)


def extend(files: dict[str, bytes], design: list) -> dict[str, bytes]:
    """Copy the source mapping. Footprint modules and PCB are provided separately."""
    devices = parts(design)
    target = files.copy()
    source = files[carrier.SCH]
    if (
        "Twin.kicad_sym" in files
        or "monitor-bom.csv" in files
        or b'"Twin:' in source
        or source.count(b"(lib_symbols") != 1
        or source.count(b"(sheet_instances") != 1
    ):
        raise ValueError("sheet_collision")
    for prefix, suffix in (("sym", "kicad_sym"), ("fp", "pretty")):
        key = prefix + "-lib-table"
        old = files[key]
        if b'"Twin"' in old or not old.rstrip().endswith(b")"):
            raise ValueError("library_collision")
        entry = carrier.table_entry(prefix, "Twin", "Twin." + suffix)
        pos = old.rindex(b")")
        target[key] = old[:pos] + (entry + "\n").encode() + old[pos:]
    library = "\n".join(_definition(kind, False) for kind in _TYPES)
    target["Twin.kicad_sym"] = (
        '(kicad_symbol_lib (version 20251024) (generator "copperloop")\n' + library + "\n)\n"
    ).encode()
    i = source.index(b"(lib_symbols") + len(b"(lib_symbols")
    j = source.index(b"(sheet_instances")
    definitions = "\n".join(_definition(kind, True) for kind in _TYPES)
    drawing = "\n".join(_block(devices))
    target[carrier.SCH] = (
        source[:i]
        + ("\n" + definitions).encode()
        + source[i:j]
        + (drawing + "\n").encode()
        + source[j:]
    )
    rows = ["reference,value,footprint,quantity,populate"]
    rows.extend(
        f"{d['ref']},{d['value']},{d['footprint']},1,{'no' if d['ref'] == 'TP1' else 'yes'}"
        for d in devices
    )
    target["monitor-bom.csv"] = ("\n".join(rows) + "\n").encode()
    return target
