"""Append a labeled monitor drawing in open sheet space. Preserve all existing instances."""

from itertools import pairwise

from sexpdata import dumps, loads

from ..board import child, children
from .contract import JOBS, need, parts, uid

# The originals use unlabelled auto-names for CC and GPIO9. A global label at a
# verified endpoint and a second at the extension keep the original net name.
TAPS = {
    "Net-(J1-CC1)": [(36, 50), (36, 47), (45, 47)],
    "Net-(J1-CC2)": [(36, 52), (36, 55), (40, 55)],
    "Net-(U3-GPIO9)": [(193, 90), (197, 90)],
}
# Origins are the left pin of the series resistor in 50 mil units.
ORIGINS = {"CTL01": ((42, 126), (102, 126)), "PWR10": ((177, 27), (177, 55)), "PWR05": ((50, 155),)}
FONT = "(font (size 1.27 1.27))"
STROKE = "(stroke (width 0.254)(type default))"
SYMS = ("R0603", "TP15", "GND")


def prop(field, value, x, y, hidden=False, rotation=0):
    return f"(property {dumps(field)} {dumps(value)} (at {x} {y} {rotation}) (effects {FONT} {'(hide yes)' if hidden else ''}))"


def pin(index, x, y, angle, kind="passive", length=2.54):
    return f'(pin {kind} line (at {x} {y} {angle})(length {length})(name "" (effects {FONT}))(number "{index}" (effects {FONT})))'


def symbol(name, embedded):
    if name == "GND":
        ref = "#PWR"
        flags = "(power global)"
        body = f"(polyline (pts (xy -1.27 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27)) {STROKE} (fill(type none)))"
        pins = pin(1, 0, 0, 270, "power_in", 1.27)
    elif name == "TP15":
        ref = "TP"
        flags = ""
        body = f"(circle (center 0 2.54) (radius 0.762) {STROKE} (fill(type none)))"
        pins = pin(1, 0, 0, 90, length=1.778)
    else:
        ref = "R"
        flags = ""
        body = f"(rectangle (start -1.016 2.54) (end 1.016 -2.54) {STROKE} (fill(type none)))"
        pins = pin(1, 0, 5.08, 270) + pin(2, 0, -5.08, 90)
    fields = prop("Reference", ref, 0, 6.35, name == "GND") + prop("Value", name, 0, -6.35)
    for field in ("Footprint", "Datasheet", "Description"):
        fields += prop(field, "", 0, 0, True)
    return (
        f'(symbol "{"CopperLoop:" if embedded else ""}{name}" {flags} (pin_numbers(hide yes))(pin_names(offset 0)(hide yes))'
        f"(exclude_from_sim no)(in_bom {'no' if name == 'TP15' else 'yes'})(on_board yes){fields}"
        f'(symbol "{name}_0_1" {body})(symbol "{name}_1_1" {pins})(embedded_fonts no))'
    )


def libraries():
    symbols = "\n".join(symbol(k, False) for k in SYMS)
    return {
        "CopperLoop.kicad_sym": f'(kicad_symbol_lib (version 20251024)(generator "copperloop")\n{symbols}\n)\n'.encode()
    }


def mm(n):
    return round(1.27 * n, 4)


def instance(project, root, name, ref, value, land, x, y, angle, fields):
    props = prop("Reference", ref, *map(mm, fields[0]), name == "GND", angle % 180)
    props += prop("Value", value, *map(mm, fields[1]), rotation=angle % 180)
    for k, v in (("Footprint", land), ("Datasheet", ""), ("Description", "")):
        props += prop(k, v, mm(x), mm(y), True)
    pins = "".join(
        f'(pin "{i}" (uuid "{uid("pin", ref, i)}"))' for i in ((1, 2) if name == "R0603" else (1,))
    )
    return (
        f'(symbol (lib_id "CopperLoop:{name}")(at {mm(x)} {mm(y)} {angle})(unit 1)'
        f"(exclude_from_sim no)(in_bom {'no' if name == 'TP15' else 'yes'})(on_board yes)(dnp no)"
        f'(uuid "{uid("symbol", ref)}"){props}{pins}'
        f'(instances(project {dumps(project)} (path "/{root}" (reference "{ref}")(unit 1)))))'
    )


def wire(x, y, u, v):
    return f'(wire(pts(xy {mm(x)} {mm(y)})(xy {mm(u)} {mm(v)}))(stroke(width 0)(type default))(uuid "{uid("wire", x, y, u, v)}"))'


def label(net, x, y, angle, local):
    name = net.lstrip("/")
    prefix = "label" if local else "global_label"
    shape = "" if local else "(shape passive)"
    justify = "left" if angle in (0, 90) else "right"
    size = 1.27 if local else 0.889
    return (
        f"({prefix} {dumps(name)} {shape} (at {x} {y} {angle})"
        f"(effects(font(size {size} {size}))(justify {justify}{' bottom' if local else ''}))"
        f'(uuid "{uid("label", net, x, y)}"))'
    )


def block(project, root, index, source, devices, origin):
    x, y = origin
    series, shunt, pad = devices
    if source in TAPS:
        path = TAPS[source]
        for a, b in pairwise(path):
            yield wire(*a, *b)
        tx, ty = path[0]
        yield f'(junction(at {mm(tx)} {mm(ty)})(diameter 0)(color 0 0 0 0)(uuid "{uid("join", index)}"))'
        yield label(source, *map(mm, path[-1]), 0, False)
    yield label(source, mm(x - 4), mm(y), 180, source.startswith("/"))
    yield wire(x - 4, y, x, y)
    # Rotation +90 puts the first pin on the left. The shunt faces down-to-up.
    for device, cx, cy, angle, fields in [
        (series, x + 4, y, 90, [(x + 4, y - 3.8), (x + 4, y - 2.2)]),
        (shunt, x + 12, y + 6, 180, [(x + 17, y + 5), (x + 17, y + 7)]),
        (pad, x + 24, y, 0, [(x + 29, y - 2), (x + 29, y)]),
    ]:
        name = device["footprint"].split(":")[1]
        yield instance(
            project,
            root,
            name,
            device["ref"],
            device["value"],
            device["footprint"],
            cx,
            cy,
            angle,
            fields,
        )
    yield wire(x + 8, y, x + 12, y)
    yield wire(x + 12, y, x + 24, y)
    yield wire(x + 12, y, x + 12, y + 2)
    yield f'(junction(at {mm(x + 12)} {mm(y)})(diameter 0)(color 0 0 0 0)(uuid "{uid("junction", index)}"))'
    yield label(pad["nets"][0], mm(x + 12), mm(y), 0, True)
    yield wire(x + 12, y + 10, x + 12, y + 11)
    yield instance(
        project,
        root,
        "GND",
        f"#PWR{701 + index}",
        "GND",
        "",
        x + 12,
        y + 11,
        0,
        [(x + 12, y + 11), (x + 12, y + 15)],
    )
    yield (
        f'(text "MONITOR  {index + 1}   /   {source.lstrip("/")}" (exclude_from_sim no)'
        f"(at {mm(x - 4)} {mm(y - 6)} 0)(effects(font(size 1.524 1.524))(justify left bottom))"
        f'(uuid "{uid("heading", index)}"))'
    )


def add(raw, job, channels):
    sheet = loads(raw.decode())
    source = JOBS[job]
    devices = parts(source, channels)
    root = child(sheet, "uuid")[1]
    project = child(
        child(
            next(s for s in children(sheet, "symbol") if child(s, "lib_id")[1] == "Device:R"),
            "instances",
        ),
        "project",
    )[1]
    existing = {
        p[2]
        for s in children(sheet, "symbol")
        for p in children(s, "property")
        if p[1] == "Reference"
    }
    need(
        not existing.intersection({d["ref"] for d in devices} | {"#PWR701", "#PWR702"}),
        "existing_schematic_reference",
    )
    origins = ORIGINS[job.split("-")[0]]
    additions = []
    for i, net in enumerate(source):
        additions.extend(block(project, root, i, net, devices[3 * i : 3 * i + 3], origins[i]))
    marker = b"(lib_symbols"
    need(raw.count(marker) == 1, "symbols")
    pos = raw.index(marker) + len(marker)
    new_lib = "\n".join(symbol(k, True) for k in SYMS)
    end = raw.rindex(b")")
    return (
        raw[:pos]
        + ("\n" + new_lib + "\n").encode()
        + raw[pos:end]
        + ("\n".join(additions) + "\n").encode()
        + raw[end:]
    )
