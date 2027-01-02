"""Self-contained original passive symbols, a connected schematic and linked footprints."""

from uuid import NAMESPACE_URL, uuid5

from sexpdata import dumps, loads

from ..board import children
from ..functional.fixture import render

STYLE = "(effects (font (size 1.27 1.27)))"
HIDDEN = "(effects (font (size 1.27 1.27)) (hide yes))"
FLAGS = "(exclude_from_sim no) (in_bom yes) (on_board yes)"
STROKE = "(stroke (width 0.254) (type default)) (fill (type none))"


def _uuid(name):
    return str(uuid5(NAMESPACE_URL, "copperloop/assembly/1/" + name))


def package(ref, b):
    return ref[0] + ("-V" if b == "GND" else "-H")


def _library(kind):
    def line(seq):
        points = " ".join(f"(xy {a} {b})" for a, b in seq)
        return f"(polyline (pts {points}) {STROKE})"

    if kind == "C":
        art = " ".join(line([(x, 2.54), (x, -2.54)]) for x in (-0.635, 0.635))
        width = 4.445
    else:
        art = f"(rectangle (start -2.54 1.27) (end 2.54 -1.27) {STROKE})"
        width = 2.54
    return f'''(symbol "CL:{kind}" (pin_names (offset 0) (hide yes)) {FLAGS}
      (property "Reference" "{kind}" (at 0 3.81 0) {STYLE})
      (property "Value" "{kind}" (at 0 -3.81 0) {STYLE})
      (property "Footprint" "" (at 0 0 0) {HIDDEN})
      (property "Datasheet" "" (at 0 0 0) {HIDDEN})
      (symbol "{kind}_0_1" {art})
      (symbol "{kind}_1_1"
        (pin passive line (at -5.08 0 0) (length {width}) (name "~" {STYLE}) (number "1" {STYLE}))
        (pin passive line (at 5.08 0 180) (length {width}) (name "~" {STYLE}) (number "2" {STYLE}))))'''


def _device(ref, value, a, b, x, y, pkg=None):
    props = []
    for num, net, sign, angle in ((1, a, -1, 180), (2, b, 1, 0)):
        near, far = round(x + sign * 5.08, 3), round(x + sign * 12.7, 3)
        props.append(f'''  (wire (pts (xy {near} {y}) (xy {far} {y})) (stroke (width 0) (type default))
    (uuid "{_uuid(ref + "wire" + str(num))}"))
  (global_label "{net}" (shape bidirectional) (at {far} {y} {angle}) {STYLE}
    (uuid "{_uuid(ref + "label" + str(num))}"))''')
    props.append(f'''  (symbol (lib_id "CL:{ref[0]}") (at {x} {y} 0) (unit 1) {FLAGS} (dnp no)
    (uuid "{_uuid(ref)}")
    (property "Reference" "{ref}" (at {x} {round(y - 5.08, 3)} 0) {STYLE})
    (property "Value" "{value}" (at {x} {round(y + 5.08, 3)} 0) {STYLE})
    (property "Footprint" "CL:{pkg or package(ref, b)}" (at {x} {y} 0) {HIDDEN})
    (property "Datasheet" "" (at {x} {y} 0) {HIDDEN})
    (pin "1" (uuid "{_uuid(ref + "pin1")}"))
    (pin "2" (uuid "{_uuid(ref + "pin2")}"))
    (instances (project "submission" (path "/{_uuid("root")}" (reference "{ref}") (unit 1)))))''')
    return "\n".join(props)


def schematic(task, choices):
    task.validate(choices)
    devices = [("J1", "PORT", "VIN", "GND"), ("J2", "PORT", "OUT", "GND")]
    devices.extend((p.ref, choices[p.ref], p.a, p.b) for p in task.parts)
    return draw_schematic(task.key, devices)


def draw_schematic(key, devices, packages=None):
    kinds = sorted({ref[0] for ref, *_ in devices})
    libraries = "\n    ".join(_library(kind) for kind in kinds)
    symbols = "\n".join(
        _device(
            *device,
            76.2 + 76.2 * (i % 2),
            round(50.8 + 30.48 * (i // 2), 3),
            pkg=(packages or {}).get(device[0]),
        )
        for i, device in enumerate(devices)
    )
    return f'''(kicad_sch (version 20241209) (generator "copperloop")
  (uuid "{_uuid("root")}") (paper "A4")
  (title_block (title "CopperLoop {key}") (rev "1"))
  (lib_symbols
    {libraries})
{symbols}
  (sheet_instances (path "/" (page "1")))
)
'''.encode()


def linked_board(task, choices):
    data = render(task, choices).decode()
    packages = {"J1": "J-V", "J2": "J-V"}
    packages.update({part.ref: package(part.ref, part.b) for part in task.parts})
    for ref, pkg in packages.items():
        data = data.replace(f'(footprint "CL-{ref[0]}-2"', f'(footprint "CL:{pkg}"', 1)
        needle = f'(property "Reference" "{ref}"'
        data = data.replace(needle, f'(path "/{_uuid(ref)}")\n    ' + needle)
    return data.encode()


def write_project(task, folder):
    """Generate the project libraries from trusted originals only, before ERC/DRC."""
    write_libraries(linked_board(task, task.initial), folder)


def write_libraries(board, folder):
    """Build local library tables from validated, host-rendered footprints."""
    (folder / "submission.kicad_pro").write_text("{}\n", encoding="utf8")
    for kind, target in [("fp", "CL.pretty"), ("sym", "CL.kicad_sym")]:
        (folder / f"{kind}-lib-table").write_text(
            f'({kind}_lib_table (version 7)\n  (lib (name "CL") (type "KiCad") '
            f'(uri "${{KIPRJMOD}}/{target}") (options "") (descr "")))\n',
            encoding="utf8",
        )
    symbols = "\n".join(_library(k).replace('symbol "CL:', 'symbol "') for k in "JRC")
    (folder / "CL.kicad_sym").write_text(
        f'(kicad_symbol_lib (version 20241209) (generator "copperloop")\n{symbols})\n',
        encoding="utf8",
    )
    library = folder / "CL.pretty"
    library.mkdir(exist_ok=True)
    seen = set()
    for fp in children(loads(board.decode()), "footprint"):
        name = fp[1].removeprefix("CL:")
        if name in seen:
            continue
        seen.add(name)
        entries = []
        for row in fp[2:]:
            if str(row[0]) in ("uuid", "at", "path"):
                continue
            if str(row[0]) == "property" and row[1] in ("Reference", "Value"):
                row[2] = "REF**" if row[1] == "Reference" else name
            entries.append(
                dumps(
                    [
                        el
                        for el in row
                        if not isinstance(el, list) or str(el[0]) not in ("net", "uuid")
                    ]
                )
            )
        content = "\n  ".join(entries)
        (library / f"{name}.kicad_mod").write_text(
            f'(footprint "{name}" (version 20240108) (generator "copperloop")\n  {content})\n',
            encoding="utf8",
        )
