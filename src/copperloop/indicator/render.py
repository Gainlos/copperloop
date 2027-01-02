"""Add only host-owned symbols and footprints to copies of normalized projects."""

from itertools import pairwise

from sexpdata import dumps, loads

from ..assembly.schematic import FLAGS, HIDDEN, STROKE, STYLE, _device, _library, _uuid
from ..board import child
from .spec import DIRECTIONS, SIGNAL, WIDTH, D, R


def _symbol(kind):
    if kind == "R":
        return _library(kind).replace("CL:", "CLX:")
    body = f"""(polyline (pts (xy 2.54 -2.54) (xy -2.54 0) (xy 2.54 2.54) (xy 2.54 -2.54)) {STROKE})
       (polyline (pts (xy -2.54 -2.54) (xy -2.54 2.54)) {STROKE})
       (polyline (pts (xy 0 1.9) (xy -1.9 3.8) (xy -1 3.8)) {STROKE})
       (polyline (pts (xy 1.27 2.54) (xy -0.63 4.44) (xy 0.27 4.44)) {STROKE})"""
    base = _library("D").replace("CL:", "CLX:")
    return (
        base.replace(f"(rectangle (start -2.54 1.27) (end 2.54 -1.27) {STROKE})", body)
        .replace('(name "~"', '(name "K"', 1)
        .replace('(name "~"', '(name "A"', 1)
    )


def devices(order, data):
    diode = (SIGNAL, "GND") if data["reverse"] else ("GND", SIGNAL)
    return [(R, data["resistor"], order.rail, SIGNAL), (D, data["led"], *diode)]


def package(ref, loc):
    return ref[0] + "-0805-" + loc[2]


def _footprint(ref, value, loc, nets=None):
    name = package(ref, loc)
    dx, dy = DIRECTIONS[loc[2]]
    if ref == D:
        dx, dy = -dx, -dy
    if nets:
        header = f'(footprint "CLX:{name}" (layer "F.Cu") (uuid "{_uuid(ref + "fp")}") (at {loc[0]} {loc[1]}) (path "/{_uuid(ref)}")'
    else:
        header = f'(footprint "{name}" (version 20240108) (generator "copperloop") (layer "F.Cu")'
    lines = [header]
    for prop, text in [
        ("Reference", ref if nets else "REF**"),
        ("Value", value if nets else name),
        ("Datasheet", ""),
        ("Description", ""),
    ]:
        uid = f'(uuid "{_uuid(ref + prop)}")' if nets else ""
        lines.append(
            f'(property "{prop}" "{text}" (at 0 0) (layer "F.Fab") (hide yes) {uid} (effects (font (size 0.6 0.6) (thickness 0.1))))'
        )
    w, h = (1.8, 1.0) if dx else (1.0, 1.8)
    uid = f'(uuid "{_uuid(ref + "court")}")' if nets else ""
    lines.append(
        f'(attr smd) (fp_rect (start {-w} {-h}) (end {w} {h}) (stroke (width 0.05) (type default)) (fill none) (layer "F.CrtYd") {uid})'
    )
    for pin, i in [(1, -1), (2, 1)]:
        props = f'(net "{nets[pin - 1]}") (uuid "{_uuid(ref + str(pin))}")' if nets else ""
        size = "1.2 1.4" if dx else "1.4 1.2"
        lines.append(
            f'(pad "{pin}" smd roundrect (at {dx * i} {dy * i}) (size {size}) (layers "F.Cu" "F.Mask" "F.Paste") (roundrect_rratio 0.2) {props})'
        )
    return "\n".join(lines) + ")"


def _append(text, nodes):
    if not text.rstrip().endswith(")"):
        raise ValueError("Incomplete KiCad document")
    return text.rstrip()[:-1] + "\n" + "\n".join(nodes) + "\n)\n"


def _supply(net):
    return f'''(symbol "CLX:{net}" (power global) (pin_names (offset 0)) {FLAGS}
    (property "Reference" "#PWR" (at 0 0 0) {HIDDEN})
    (property "Value" "{net}" (at 0 2.54 0) {STYLE})
    (property "Footprint" "" (at 0 0 0) {HIDDEN})
    (property "Datasheet" "" (at 0 0 0) {HIDDEN})
    (symbol "{net}_0_1" (polyline (pts (xy -1 0) (xy 1 0)) {STROKE}))
    (symbol "{net}_1_1" (pin power_in line (at 0 0 90) (length 0) (hide yes)
    (name "{net}" {STYLE}) (number "1" {STYLE}))))'''


def _connect(entry, index):
    for item in loads("(" + entry + ")"):
        if str(item[0]) != "global_label" or item[1] == SIGNAL:
            yield dumps(item)
            continue
        net = item[1]
        x, y = child(item, "at")[1:3]
        label = "#PWR091" + str(index)
        yield f'''(symbol (lib_id "CLX:{net}") (at {x} {y} 0) (unit 1) {FLAGS} (dnp no)
           (uuid "{_uuid(label)}")
           (property "Reference" "{label}" (at {x} {y} 0) {HIDDEN})
           (property "Value" "{net}" (at {x} {round(y - 2.54, 3)} 0) {STYLE})
           (property "Footprint" "" (at {x} {y} 0) {HIDDEN})
           (property "Datasheet" "" (at {x} {y} 0) {HIDDEN})
           (pin "1" (uuid "{_uuid(label + "pin")}"))
           (instances (project "submission" (path "/{_uuid("root")}" (reference "{label}") (unit 1)))))'''


def apply(order, board, data):
    folder = board.parent
    sheet = board.with_suffix(".kicad_sch")
    schematic = sheet.read_text(encoding="utf8")
    root = schematic.split('(uuid "', 1)[1].split('"', 1)[0]
    if "CLX:" in schematic or SIGNAL in schematic:
        raise ValueError("Conflicting extension library")
    symbols = "\n".join([_symbol("R"), _symbol("D"), _supply(order.rail), _supply("GND")])
    schematic = schematic.replace("(lib_symbols", "(lib_symbols\n" + symbols, 1)
    ts = []
    additions = []
    lib = folder / "CLX.pretty"
    lib.mkdir()
    for i, (ref, value, a, b) in enumerate(devices(order, data)):
        location = data["place"][ref]
        pkg = package(ref, location)
        x, y = order.schematic_xy
        entry = _device(ref, value, a, b, round(x + 60.96 * i, 3), y, pkg=pkg)
        ts.append(
            "\n".join(_connect(entry, i))
            .replace("CL:", "CLX:")
            .replace(_uuid("root"), root)
            .replace('(project "submission"', f'(project "{board.stem}"')
        )
        additions.append(_footprint(ref, value, location, (a, b)))
        (lib / (pkg + ".kicad_mod")).write_text(_footprint(ref, value, location), encoding="utf8")
    sheet.write_text(_append(schematic, ts), encoding="utf8")
    for j, (net, points) in enumerate(zip((order.rail, SIGNAL, "GND"), data["paths"], strict=True)):
        for k, ((x, y), (u, v)) in enumerate(pairwise(points)):
            uid = _uuid(f"trace{j}/{k}")
            additions.append(
                f'(segment (start {x} {y}) (end {u} {v}) (width {WIDTH}) (layer "F.Cu") (net "{net}") (uuid "{uid}"))'
            )
    board.write_text(_append(board.read_text(encoding="utf8"), additions), encoding="utf8")
    for kind, suffix in [("fp", "pretty"), ("sym", "kicad_sym")]:
        table = folder / f"{kind}-lib-table"
        row = f'(lib (name "CLX") (type "KiCad") (uri "${{KIPRJMOD}}/CLX.{suffix}") (options "") (descr ""))'
        table.write_text(_append(table.read_text(encoding="utf8"), [row]), encoding="utf8")
    original = symbols.replace('(symbol "CLX:', '(symbol "')
    (folder / "CLX.kicad_sym").write_text(
        f'(kicad_symbol_lib (version 20241209) (generator "copperloop")\n{original})\n',
        encoding="utf8",
    )
