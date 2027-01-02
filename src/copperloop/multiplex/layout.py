"""Compile the small ADC fixture. Every location uses the same unconcealed land pattern."""

from ..transferlab import board
from . import carrier, drawing, limits

PATHS = dict(pcb=carrier.PCB, schematic=carrier.SCH, project=carrier.PRO)
SITES = tuple(range(1, 11))


def mount(part, position):
    """Reuse the local 0603 and test land shapes, binding each to its actual symbol."""
    alias = part["footprint"].split(":")[1]
    ref = part["ref"]
    body = board._module(alias, dict(part, footprint="CopperLoop:" + alias), [*position, 0])
    body = (
        body.replace('"CopperLoop:', '"Twin:')
        .replace(board.uid("symbol", ref), carrier.uid("symbol", ref))
        .replace(board.uid("footprint", ref), carrier.uid("footprint", ref))
    )
    props = "".join(
        f'(property "{field}" "" (at 0 0) (layer "F.Fab") (hide yes) '
        f'(uuid "{carrier.uid("footprint", ref, field)}") (effects (font (size 1.27 1.27))))\n'
        for field in ("Datasheet", "Description")
    )
    return body.replace("(attr ", props + "(attr ", 1)


def files(design, site):
    limits.validate("balanced", design)
    if type(site) is not int or site not in SITES:
        raise ValueError("site")
    # A rigid translation moves TP1 to the numbered contact on the test fixture.
    x = 111 + 2.5 * (site - 1)
    centre = x + 0.825
    sensor = x + 6.5
    loc = {
        "R3": (x, 105),
        "R4": (x, 113),
        "R5": (x + 3.3, 109),
        "TP1": (sensor, 109),
        "C1": (sensor + 0.825, 105),
    }
    raw = drawing.extend(carrier.files(), design)
    objects = []
    for part in drawing.parts(design):
        alias = part["footprint"].split(":")[1]
        raw["Twin.pretty/" + alias + ".kicad_mod"] = board._module(alias).encode()
        objects.append(mount(part, loc[part["ref"]]))

    def connect(net, *points):
        for a, b in zip(points, points[1:], strict=False):
            objects.append(carrier.segment(net, a, b, layer="B.Cu", width=0.2))

    for name, level in (("A", 105), ("B", 113)):
        connect(name, carrier.PADS[name], (x - 0.825, level))
    isolated = design[0] == "isolated"
    node = "M" if isolated else "P"
    spine = [(centre, level) for level in ((105, 109, 113) if isolated else (105, 107, 109, 113))]
    connect(node, *spine)
    connect(node, (centre, 109), (x + 2.475, 109))
    if isolated:
        connect("P", (x + 4.125, 109), (sensor, 109), (sensor, 105))
    else:
        connect("P", (centre, 107), (sensor, 107))
        connect("P", (sensor, 105), (sensor, 107), (sensor, 109))
    original = raw[carrier.PCB]
    raw[carrier.PCB] = original[: original.rindex(b")")] + ("\n".join(objects) + "\n)\n").encode()
    return raw
