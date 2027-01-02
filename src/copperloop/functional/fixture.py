"""Original, deterministic THT test coupons. Only component Value tokens are mutable."""

import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from ..board import child, children, read_board

NODES = {"GND": 1, "VIN": 2, "OUT": 3, "MID": 4}
TOKEN = re.compile(rb'\(property "Value" "([0-9.kRnu]+)"')
LIMIT = 64 * 1024


class InvalidArtifact(ValueError):
    """Rejected before invoking native tools."""


def _id(name):
    return f'(uuid "{uuid5(NAMESPACE_URL, "copperloop/passive/1/" + name)}")'


def _property(ref, field, text, y):
    layer = "F.SilkS" if field == "Reference" else "F.Fab"
    return (
        f'(property "{field}" "{text}" (at 0 {y}) (layer "{layer}") '
        f"{_id(ref + field)} (effects (font (size 1 1) (thickness 0.15))))"
    )


def _footprint(ref, value, x, y, points):
    props = (
        _property(ref, "Reference", ref, -6.5 if y == 99 else -2.5)
        + "\n    "
        + _property(ref, "Value", value, 0)
    )
    lines = [
        f'  (footprint "CL-{ref[0]}-2" (layer "F.Cu") {_id(ref)} (at {x} {y})',
        f"    {props}",
        "    (attr through_hole)",
    ]
    for i, (dx, dy, net) in enumerate(points, 1):
        shape = "rect" if i == 1 else "circle"
        lines.append(
            f'    (pad "{i}" thru_hole {shape} (at {dx} {dy}) (size 1.8 1.8) (drill 0.9) '
            f'(layers "*.Cu" "*.Mask") (net {NODES[net]} "{net}") {_id(ref + ":" + str(i))})'
        )
    return "\n".join(lines) + "\n  )"


def render(task, choices=None):
    if choices is None:
        choices = task.initial
    task.validate(choices)
    xs = {"VIN": 105, "OUT": 127}
    if any(p.a == "MID" for p in task.parts):
        xs.update(MID=127, OUT=149)
    end = xs["OUT"] + 10
    lines = [
        """(kicad_pcb (version 20240108) (generator "copperloop")
  (general (thickness 1.6))
  (paper "A4")
  (layers
    (0 "F.Cu" signal)
    (31 "B.Cu" signal)
    (36 "B.SilkS" user "B.Silkscreen")
    (37 "F.SilkS" user "F.Silkscreen")
    (38 "B.Mask" user)
    (39 "F.Mask" user)
    (44 "Edge.Cuts" user)
    (49 "F.Fab" user)
  )
  (setup (pad_to_mask_clearance 0))
  (net 0 "")"""
    ]
    lines.extend(
        f'  (net {n} "{name}")' for name, n in NODES.items() if name in xs or name == "GND"
    )
    lines.append(
        f"  (gr_rect (start 100 82) (end {end + 5} 114) (stroke (width 0.05) (type default)) "
        f'(fill none) (layer "Edge.Cuts") {_id("edge")})'
    )

    def track(a, b, c, d, net):
        lines.append(
            f"  (segment (start {a} {b}) (end {c} {d}) (width 0.4) "
            f'(layer "F.Cu") (net {NODES[net]}) {_id(f"{a} {b} {c} {d}")})'
        )

    for ref, x, net in (("J1", 105, "VIN"), ("J2", end, "OUT")):
        lines.append(_footprint(ref, "PORT", x, 90, [(0, 0, net), (0, 18, "GND")]))
    track(xs["OUT"], 90, end, 90, "OUT")
    prev = 105
    for p in task.parts:
        if p.b == "GND":
            x = xs[p.a]
            lines.append(
                _footprint(p.ref, choices[p.ref], x, 99, [(0, -3.81, p.a), (0, 3.81, p.b)])
            )
            track(x, 90, x, 95.19, p.a)
            track(x, 102.81, x, 108, p.b)
            track(prev, 108, x, 108, "GND")
            prev = x
        else:
            x = (xs[p.a] + xs[p.b]) // 2
            lines.append(
                _footprint(p.ref, choices[p.ref], x, 90, [(-3.81, 0, p.a), (3.81, 0, p.b)])
            )
            track(xs[p.a], 90, x - 3.81, 90, p.a)
            track(x + 3.81, 90, xs[p.b], 90, p.b)
    track(prev, 108, end, 108, "GND")
    return ("\n".join([*lines, ")", ""])).encode()


def validate_bytes(task, data):
    """Exact source template check before parsing or running KiCad."""
    matches = TOKEN.findall(data)
    if len(matches) != len(task.parts):
        raise InvalidArtifact("value_tokens")
    choices = {p.ref: token.decode("ascii") for p, token in zip(task.parts, matches, strict=True)}
    try:
        expected = render(task, choices)
    except ValueError as exc:
        raise InvalidArtifact("catalogue") from exc
    if data != expected:
        raise InvalidArtifact("protected_content")
    return choices


def read_submission(task, source: Path):
    if source.is_symlink() or not source.is_file() or source.suffix != ".kicad_pcb":
        raise InvalidArtifact("missing_or_linked_board")
    with source.open("rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise InvalidArtifact("size_limit")
    return data, validate_bytes(task, data)


def extract(task, board, choices):
    """Recover pin connectivity and values from the native, refilled and saved board."""
    records = {}
    for fp in children(read_board(board), "footprint"):

        def field(name, fp=fp):
            (value,) = [p[2] for p in children(fp, "property") if p[1] == name]
            return value

        ref = field("Reference")
        pads = sorted(children(fp, "pad"), key=lambda pad: pad[1])
        if [p[1] for p in pads] != ["1", "2"] or ref in records:
            raise ValueError("Non-unique pin or reference after KiCad round-trip")
        a, b = [child(p, "net")[1] for p in pads]
        records[ref] = (field("Value"), a, b)
    expected = {"J1": ("PORT", "VIN", "GND"), "J2": ("PORT", "OUT", "GND")}
    expected.update({p.ref: (choices[p.ref], p.a, p.b) for p in task.parts})
    if records != expected:
        raise ValueError("KiCad round-trip changed the device values or the netlist")
    return {p.ref: records[p.ref] for p in task.parts}
