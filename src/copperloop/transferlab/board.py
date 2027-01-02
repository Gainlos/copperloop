"""Append one or two back-side monitor cells to a KiCad 10 PCB without rewriting it."""

from itertools import pairwise

from sexpdata import Symbol, dumps, loads

from ..board import children
from .contract import parts, uid

WIRE_MM = 0.2
VIA_MM = 0.6
DRILL_MM = 0.3


def place(origin, dx, dy):
    """Transform a local millimetre offset by a quarter turn about origin."""
    x, y, angle = origin
    u, v = {0: (dx, dy), 90: (dy, -dx), 180: (-dx, -dy), 270: (-dy, dx)}[angle]
    return [round(x + u, 6), round(y + v, 6)]


def geometry(sources, channels):
    """Project the cell before or after value selection. Origin is the series input pad."""
    placements, tracks, vias = {}, [], []
    if not 1 <= len(sources) <= 2 or len(sources) != len(channels):
        raise ValueError("channel_count")
    for i, (source, cell) in enumerate(zip(sources, channels, strict=True)):
        origin, sign = cell["origin"], cell["sign"]
        if (
            type(sign) is not int
            or sign not in (-1, 1)
            or type(origin[2]) is not int
            or origin[2] not in (0, 90, 180, 270)
        ):
            raise ValueError("invalid_orientation")
        if type(cell["via"]) is not bool or (cell["stub"] is not None and not cell["via"]):
            raise ValueError("invalid_via")
        for ref, dx, dy in (
            (f"R{701 + 2 * i}", 0.825, 0),
            (f"R{702 + 2 * i}", 0.825, 2),
            (f"TP{701 + i}", 3.9, 1),
        ):
            placements[ref] = [*place(origin, dx, dy * sign), origin[2]]
        tap = list(cell["tap"])
        if cell["via"]:
            vias.append(dict(net=source, at=tap))
        if cell["stub"] is not None:
            tracks.append(dict(net=source, layer="F.Cu", points=[list(cell["stub"]), tap]))
        points = [tap, *[list(b) for b in cell["bends"]], list(origin[:2])]
        tracks.append(dict(net=source, layer="B.Cu", points=points))
        cross = [place(origin, 1.65, sign * n) for n in range(3)]
        port = f"/PROBE{i}"
        tracks.append(dict(net=port, layer="B.Cu", points=cross))
        tracks.append(dict(net=port, layer="B.Cu", points=[cross[1], place(origin, 3.9, sign)]))
    if any(a == b for row in tracks for a, b in pairwise(row["points"])):
        raise ValueError("zero_length_segment")
    return dict(placements=placements, tracks=tracks, vias=vias)


def _coords(xy):
    if len(xy) != 2 or any(
        type(n) not in (int, float) or not -10000 <= n <= 10000 or round(n, 6) != n for n in xy
    ):
        raise ValueError("invalid_board_coordinate")
    return " ".join(f"{n:.6f}" for n in xy)


def _module(kind, device=None, location=None):
    """One source of geometry for independent front templates and placed back instances."""
    placed = device is not None
    face = "B" if placed else "F"
    mirror = "(justify mirror)" if placed else ""
    ref = device["ref"] if placed else "REF**"
    value = device["value"] if placed else kind
    angle = location[2] if placed else 0
    name = device["footprint"] if placed else kind

    def key(tag):
        return f'(uuid "{uid("footprint", ref, tag)}")' if placed else ""

    if placed:
        if name != "CopperLoop:" + kind or type(angle) is not int or angle not in (0, 90, 180, 270):
            raise ValueError("invalid_board_footprint")
        identity = (
            f'(uuid "{uid("footprint", ref)}") (at {_coords(location[:2])} {angle}) '
            f'(path "/{uid("symbol", ref)}")'
        )
    else:
        identity = '(version 20260206) (generator "copperloop")'
    rows = [f'(footprint {dumps(name)} {identity} (layer "{face}.Cu")']
    for field, text, dy in (("Reference", ref, 0), ("Value", value, 1.5 if placed else -1.5)):
        rows.append(
            f'(property "{field}" {dumps(text)} (at 0 {dy} {angle}) '
            f'(layer "{face}.Fab") {key(field)} '
            f"(effects (font (size 0.6 0.6) (thickness 0.1)) {mirror}))"
        )
    probe = kind == "TP15"
    if probe:
        rows.append("(attr smd exclude_from_pos_files exclude_from_bom)")
        shape = "fp_circle (center 0 0) (end 1.25 0)"
    else:
        rows.append("(attr smd)")
        for direction in (-1, 1):
            y = 0.5225 * direction
            rows.append(
                f"(fp_line (start -0.237258 {y}) (end 0.237258 {y}) "
                f'(stroke (width 0.12) (type default)) (layer "{face}.SilkS") {key(f"line{direction}")})'
            )
        shape = "fp_rect (start -1.48 -0.73) (end 1.48 0.73)"
    rows.append(
        f"({shape} (stroke (width 0.05) (type default)) (fill no) "
        f'(layer "{face}.CrtYd") {key("courtyard")})'
    )
    pads = (0,) if probe else (-0.825, 0.825)
    for n, x in enumerate(pads, 1):
        net = f"(net {dumps(device['nets'][n - 1])})" if placed else ""
        style = "circle" if probe else "roundrect"
        dimensions = "1.5 1.5" if probe else "0.8 0.95"
        paste = "" if probe else f'"{face}.Paste"'
        rounding = "" if probe else "(roundrect_rratio 0.25)"
        rows.append(
            f'(pad "{n}" smd {style} (at {x} 0 {angle}) (size {dimensions}) '
            f'(layers "{face}.Cu" "{face}.Mask" {paste}) {rounding} {net} {key(f"pad{n}")})'
        )
    return "\n".join([*rows, ")", ""])


def libraries() -> dict[str, bytes]:
    """Generate only the two project-local library modules. No candidate data is used."""
    return {
        f"CopperLoop.pretty/{kind}.kicad_mod": _module(kind).encode() for kind in ("R0603", "TP15")
    }


def add(pcb: bytes, sources: list[str], channels: list[dict]) -> bytes:
    """Append validated cells. Existing fills require a separate native refill before checks."""
    root = loads(pcb.decode())
    if (
        not isinstance(root, list)
        or not root
        or root[0] != Symbol("kicad_pcb")
        or not pcb.rstrip().endswith(b")")
    ):
        raise ValueError("expected_transfer_board")
    scene = geometry(sources, channels)
    devices = parts(sources, channels)
    existing = {
        row[2]
        for fp in children(root, "footprint")
        for row in children(fp, "property")
        if row[1] == "Reference"
    }
    if existing.intersection(scene["placements"]):
        raise ValueError("duplicate_board_reference")
    pads = [pad for fp in children(root, "footprint") for pad in children(fp, "pad")]
    nets = {n[1] for item in [*root[1:], *pads] for n in children(item, "net")}
    if any(f"/PROBE{i}" in nets for i in range(len(channels))):
        raise ValueError("duplicate_board_net")
    objects = []
    for device in devices:
        location = scene["placements"][device["ref"]]
        objects.append(_module("TP15" if len(device["nets"]) == 1 else "R0603", device, location))
    for i, via in enumerate(scene["vias"]):
        objects.append(
            f"(via (at {_coords(via['at'])}) (size {VIA_MM}) (drill {DRILL_MM}) "
            f'(layers "F.Cu" "B.Cu") (net {dumps(via["net"])}) (uuid "{uid("via", i)}"))'
        )
    for i, track in enumerate(scene["tracks"]):
        for j, (a, b) in enumerate(pairwise(track["points"])):
            objects.append(
                f"(segment (start {_coords(a)}) (end {_coords(b)}) (width {WIRE_MM}) "
                f'(layer "{track["layer"]}") (net {dumps(track["net"])}) '
                f'(uuid "{uid("segment", i, j)}"))'
            )
    pos = pcb.rindex(b")")
    return pcb[:pos] + ("\n".join(objects) + "\n").encode() + pcb[pos:]
