"""Append the monitor to the unused lower-left area of the approved SNS07 sheet.

A rail represents one net. Each passive occupies a separate column, with its body
in the first gap below its upper terminal. Wires crossing unrelated rails are
unbroken. Every intentional tee is split and marked with a junction.
"""

import re
from copy import deepcopy

from sexpdata import Symbol, dumps, loads

from ..board import child, children
from .schema import footprint, uid

NETS = ("/LED_PWM", "/T1", "/T2", "/T3", "/T4", "/MON", "GND")
GROUND = "#PWR101"
# All coordinates are in 50 mil schematic grid units until serialization.
LEFT = 31
TOP = 156
FIRST = 48
PITCH = 26


def _expr(kind, *fields):
    return [Symbol(kind), *fields]


def _point(x, y):
    return round(1.27 * x, 2), round(1.27 * y, 2)


def _at(x, y, angle=0):
    return _expr("at", *_point(x, y), angle)


def _font(size, *align):
    return _expr(
        "effects", _expr("font", _expr("size", size, size)), _expr("justify", *map(Symbol, align))
    )


def _identity(*path):
    return _expr("uuid", uid(*path))


def _symbols(sheet):
    if str(sheet[0]) != "kicad_sch" or child(sheet, "paper")[1:] != ["A3"]:
        raise ValueError("expected SNS07 A3 schematic")
    existing = {}
    for symbol in children(sheet, "symbol"):
        (ref,) = (p[2] for p in children(symbol, "property") if p[1] == "Reference")
        existing[ref] = symbol
    # Only reuse symbols already embedded in the source. No external library resolution.
    templates = {}
    for key, lib in (
        ("R8", "PPG:R"),
        ("C5", "PPG:C"),
        ("TP1", "PPG:TestPoint"),
        ("#PWR11", "power:GND"),
    ):
        if key not in existing or child(existing[key], "lib_id")[1] != lib:
            raise ValueError("missing SNS07 symbol template")
        templates[lib] = existing[key]
    return existing, templates


def _instance(templates, ref, value, x, y, angle=0):
    if ref == GROUND:
        lib, land = "power:GND", ""
        fields = [(x, y + 1), (x + 1, y + 3)]
    elif ref == "TP101":
        lib, land = "PPG:TestPoint", footprint(ref)
        fields = [(x + 2, y - 3), (x + 2, y - 1)]
    else:
        lib, land = "PPG:" + ref[0], footprint(ref)
        fields = [(x + 3, y - 1), (x + 3, y + 1)]
    obj = deepcopy(templates[lib])
    child(obj, "at")[:] = _at(x, y, angle)
    child(obj, "uuid")[1] = uid("symbol", ref)
    props = {p[1]: p for p in children(obj, "property")}
    for entry in props.values():
        child(entry, "at")[:] = _at(x, y)
    for name, content, pos in zip(("Reference", "Value"), (ref, value), fields, strict=True):
        entry = props[name]
        entry[2] = content
        child(entry, "at")[:] = _at(*pos)
        # KiCad mirrors the justification of fields on a half-turned symbol.
        child(entry, "effects")[:] = _font(1.27, "right" if angle == 180 else "left")
    props["Footprint"][2] = land
    for pin in children(obj, "pin"):
        child(pin, "uuid")[1] = uid("sch-pin", ref, pin[1])
    path = child(child(child(obj, "instances"), "project"), "path")
    child(path, "reference")[1] = ref
    return obj


def _wire(x1, y1, x2, y2):
    return _expr(
        "wire",
        _expr("pts", _expr("xy", *_point(x1, y1)), _expr("xy", *_point(x2, y2))),
        _expr("stroke", _expr("width", 0), _expr("type", Symbol("default"))),
        _identity("sch-wire", x1, y1, x2, y2),
    )


def _parts(parts, existing):
    if not isinstance(parts, list) or not 2 <= len(parts) <= 6:
        raise ValueError("expected one to five passives and one test point")
    seen = set()
    for item in parts:
        if not isinstance(item, dict):
            raise ValueError("invalid part")
        ref, value, nets = (item.get(k) for k in ("ref", "value", "nets"))
        if not (
            isinstance(ref, str)
            and re.fullmatch(r"(?:[RC]10[1-5]|TP101)", ref)
            and ref not in seen
            and ref not in existing
            and isinstance(value, str)
            and re.fullmatch(r"[A-Za-z0-9.]+", value)
            and len(value) <= 16
            and isinstance(nets, list)
            and all(net in NETS for net in nets)
        ):
            raise ValueError("invalid monitor part")
        if ref == "TP101":
            if nets != ["/MON"] or value != "MON":
                raise ValueError("invalid monitor port")
        elif len(nets) != 2 or nets[0] == nets[1]:
            raise ValueError("invalid passive terminals")
        seen.add(ref)
    if "TP101" not in seen or GROUND in existing:
        raise ValueError("missing port or duplicate ground symbol")
    return [item for item in parts if item["ref"] != "TP101"]


def _draw(passives, templates):
    used = {"/MON"} | {net for part in passives for net in part["nets"]}
    rows = {net: TOP + i * 10 for i, net in enumerate(n for n in NETS if n in used)}
    taps = {net: [LEFT] for net in rows}
    yield _expr(
        "text",
        "ECO  /  PWM monitor",
        _expr("exclude_from_sim", Symbol("no")),
        _at(16, 148),
        _font(2.54, "left", "bottom"),
        _identity("sch-title"),
    )

    def order(part):
        return (*sorted(rows[n] for n in part["nets"]), part["ref"])

    for i, part in enumerate(sorted(passives, key=order)):
        x = FIRST + i * PITCH
        a, b = part["nets"]
        taps[a].append(x)
        taps[b].append(x)
        upper, lower = sorted((rows[a], rows[b]))
        y = upper + 5
        # R and C pin 1 is three grid units above the origin at zero rotation.
        angle = 0 if rows[a] == upper else 180
        yield _instance(templates, part["ref"], part["value"], x, y, angle)
        yield _wire(x, upper, x, y - 3)
        yield _wire(x, y + 3, x, lower)

    tp = FIRST + len(passives) * PITCH
    taps["/MON"].append(tp)
    yield _instance(templates, "TP101", "MON", tp, rows["/MON"])
    for net, y in rows.items():
        if net == "GND":
            yield _wire(LEFT, y, LEFT, y + 3)
            yield _instance(templates, GROUND, "GND", LEFT, y + 3)
        else:
            yield _expr(
                "label",
                net.removeprefix("/"),
                _at(LEFT, y, 180),
                _font(1.27, "right", "bottom"),
                _identity("sch-label", net),
            )
        xs = taps[net]
        for a, b in zip(xs[:-1], xs[1:], strict=True):
            yield _wire(a, y, b, y)
        for x in xs[1:-1]:
            yield _expr(
                "junction",
                _at(x, y)[:3],
                _expr("diameter", 0),
                _expr("color", 0, 0, 0, 0),
                _identity("sch-junction", x, y),
            )


def add(original: bytes, parts: list[dict], tracks: list[dict]) -> bytes:
    """Compile only logical pin order. Copper geometry belongs to the PCB adapter."""
    del tracks
    sheet = loads(original.decode("utf-8-sig"))
    existing, templates = _symbols(sheet)
    passives = _parts(parts, existing)
    end = len(original.rstrip()) - 1
    if original[end : end + 1] != b")":
        raise ValueError("unexpected schematic trailer")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    extra = newline.join(b"\t" + dumps(expr).encode("utf-8") for expr in _draw(passives, templates))
    return original[:end] + extra + newline + original[end:]
