"""Append an SNS07 extension to KiCad 10 board bytes. Refill on the caller's copy."""

import math
import re
from copy import deepcopy
from itertools import pairwise

from sexpdata import Symbol, dumps, loads

from ..board import child, children
from .schema import footprint, uid

_SOURCE = {"R": "R8", "C": "C5", "T": "TP5"}
_NETS = {"/LED_PWM", "GND", "/MON", "/T1", "/T2", "/T3", "/T4"}


def _mm(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("invalid_dimension")
    return round(value, 6)  # KiCad's internal unit is one nm.


def _field(fp, name):
    (field,) = [p for p in children(fp, "property") if p[1] == name]
    return field


def _place(templates, part):
    ref, angle, nets = part["ref"], part["angle"], part["nets"]
    if (
        not re.fullmatch(r"[RC]10[1-5]|TP101", ref)
        or type(angle) is not int
        or angle not in (0, 90, 180, 270)
    ):
        raise ValueError("unsupported_placement")
    if not set(nets) <= _NETS or (ref == "TP101" and nets != ["/MON"]):
        raise ValueError("invalid_pad_nets")
    # These three source footprints are on the front and unrotated. Their
    # graphics and pad centres stay in local coordinates. Pad angles are global.
    fp = deepcopy(templates.get(_SOURCE[ref[0]]))
    if (
        not fp
        or fp[1] != footprint(ref)
        or child(fp, "layer")[1] != "F.Cu"
        or child(fp, "at")[3:] not in ([], [0])
    ):
        raise ValueError("unexpected_template")
    child(fp, "at")[1:] = [_mm(part["x"]), _mm(part["y"]), angle]
    child(fp, "path")[1] = "/" + uid("symbol", ref)
    child(fp, "uuid")[1] = uid("footprint", ref)
    reference = _field(fp, "Reference")
    reference[2] = ref
    _field(fp, "Value")[2] = part["value"]
    # Put front references underneath horizontal parts or to the right of
    # vertical parts. Keep the template's original standoff and visible ink.
    label = child(reference, "at")
    if angle >= 180:
        label[2] = -label[2]
    for index, member in enumerate(fp[2:]):
        if children(member, "uuid"):
            child(member, "uuid")[1] = uid("footprint", ref, index)
        if str(member[0]) in ("property", "fp_text"):
            child(member, "at")[3:] = [angle % 180 if member is reference else angle]
    pads = {p[1]: p for p in children(fp, "pad")}
    if len(nets) != (1 if ref == "TP101" else 2) or len(nets) != len(pads):
        raise ValueError("pad_count_mismatch")
    for number, net in enumerate(nets, 1):
        pad = pads[str(number)]
        child(pad, "net")[1] = net
        child(pad, "at")[3:] = [angle]
    return fp


def _segments(index, track):
    net, layer, width = track["net"], track["layer"], _mm(track["width"])
    points = [(_mm(x), _mm(y)) for x, y in track["points"]]
    if net not in _NETS or layer not in ("F.Cu", "B.Cu") or width <= 0 or len(points) < 2:
        raise ValueError("invalid_track")
    for step, (start, end) in enumerate(pairwise(points)):
        if start == end:
            raise ValueError("zero_length_segment")
        yield [
            Symbol("segment"),
            [Symbol("start"), *start],
            [Symbol("end"), *end],
            [Symbol("width"), width],
            [Symbol("layer"), layer],
            [Symbol("net"), net],
            [Symbol("uuid"), uid("segment", index, step)],
        ]


def add(original: bytes, parts: list[dict], tracks: list[dict]) -> bytes:
    """Compile validated parts and polylines. KiCad 10 declares nets by name on pads.

    All pre-existing objects, including the old zone fills, survive byte for byte.
    Save a native refill before using these bytes for any connectivity decision.
    """
    board = loads(original.decode("utf-8"))
    if (
        not isinstance(board, list)
        or not board
        or board[0] != Symbol("kicad_pcb")
        or not original.rstrip().endswith(b")")
    ):
        raise ValueError("expected_board")
    templates = {_field(fp, "Reference")[2]: fp for fp in children(board, "footprint")}
    refs = {p["ref"] for p in parts}
    if not 2 <= len(parts) <= 6 or "TP101" not in refs:
        raise ValueError("expected_passives_and_probe")
    if refs & templates.keys() or len(refs) != len(parts):
        raise ValueError("duplicate_reference")
    additions = [_place(templates, part) for part in parts]
    for index, track in enumerate(tracks):
        additions.extend(_segments(index, track))
    suffix = original.rindex(b")")
    data = "".join("\t" + dumps(obj) + "\n" for obj in additions)
    return original[:suffix] + data.encode("utf-8") + original[suffix:]
