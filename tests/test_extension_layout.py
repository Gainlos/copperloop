"""Synthetic footprints only. No upstream PCB or external KiCad installation needed."""

from copy import deepcopy

import pytest
from sexpdata import loads

from copperloop.board import child, children
from copperloop.extension import layout
from copperloop.extension.schema import footprint, uid


def _template(name):
    probe = name == "TP5"
    land = footprint("TP101" if probe else name)
    pads = (
        '(pad "1" smd circle (at 0 0) (size 1.5 1.5) (layers "F.Cu" "F.Mask") '
        '(net "GND") (uuid "probe-pad"))'
        if probe
        else "".join(
            f'(pad "{i}" smd rect (at {x} 0) (net "GND") (uuid "{name}-{i}"))'
            for i, x in ((2, 1), (1, -1))
        )
    )
    return f"""(footprint "{land}" (layer "F.Cu") (at 10 10) (uuid "{name}-root")
    (property "Reference" "{name}" (at 0 2 0) (uuid "{name}-reference"))
    (property "Value" "placeholder" (at 0 0 0) (uuid "{name}-value"))
    (path "/{name}") (fp_line (start 0 0) (end 1 1) (uuid "{name}-line")) {pads})"""


BOARD = (
    "(kicad_pcb\n (version 20260206)\n"
    + "".join(map(_template, ("R8", "C5", "TP5")))
    + '\n(zone (net "GND") (filled_polygon (layer "F.Cu")))\n)\r\n'
).encode()
PARTS = [
    dict(ref="R103", value="10k", nets=["/LED_PWM", "/T2"], x=110, y=119, angle=0),
    dict(ref="R101", value="68k", nets=["/T2", "/MON"], x=115, y=119, angle=90),
    dict(ref="C104", value="1u", nets=["/MON", "GND"], x=120, y=119, angle=180),
    dict(ref="C102", value="1n", nets=["/T2", "GND"], x=110, y=114, angle=270),
    dict(ref="TP101", value="MON", nets=["/MON"], x=120, y=114, angle=0),
]
TRACK = dict(net="/T2", layer="F.Cu", width=0.25, points=[[111, 119], [112, 120], [115, 120]])


def test_append_preserves_old_bytes_pad_numbers_orientation_and_symbol_identity():
    tracks = [TRACK, dict(TRACK, layer="B.Cu", net="GND", points=[[1, 2], [3, 4]])]
    saved = deepcopy((PARTS, tracks))
    data = layout.add(BOARD, PARTS, tracks)
    assert data == layout.add(BOARD, PARTS, tracks)
    assert (PARTS, tracks) == saved
    assert data.startswith(BOARD[:-3]) and data.endswith(b")\r\n")
    board = loads(data.decode())
    assert board[: len(loads(BOARD.decode()))] == loads(BOARD.decode())
    new = children(board, "footprint")[3:]
    for part, fp in zip(PARTS, new, strict=True):
        ref, angle = part["ref"], part["angle"]
        assert fp[1] == footprint(ref)
        assert child(fp, "path")[1] == "/" + uid("symbol", ref)
        assert child(fp, "at")[1:] == [part["x"], part["y"], angle]
        label, value = children(fp, "property")
        assert label[2] == ref and value[2] == part["value"]
        assert child(label, "at")[1:] == [0, 2 if angle < 180 else -2, angle % 180]
        for pad in children(fp, "pad"):
            assert child(pad, "net")[1] == part["nets"][int(pad[1]) - 1]
            assert child(pad, "at")[3] == angle
    assert child(child(new[-1], "pad"), "layers")[1:] == ["F.Cu", "F.Mask"]
    segments = children(board, "segment")
    assert [child(s, "layer")[1] for s in segments] == ["F.Cu", "F.Cu", "B.Cu"]
    assert [child(s, "net")[1] for s in segments] == ["/T2", "/T2", "GND"]
    assert child(segments[0], "end")[1:] == child(segments[1], "start")[1:] == [112, 120]
    assert child(segments[1], "width")[1] == 0.25
    ids = [
        child(obj, "uuid")[1]
        for fp in children(board, "footprint")
        for obj in (fp, *fp[2:])
        if children(obj, "uuid")
    ] + [child(s, "uuid")[1] for s in segments]
    assert len(set(ids)) == len(ids)


def test_smallest_and_largest_extension_and_duplicate_rejection():
    small = [dict(PARTS[0], nets=["/LED_PWM", "/MON"]), PARTS[-1]]
    large = [*PARTS, dict(PARTS[2], ref="C105", x=125)]
    for parts in (small, large):
        data = layout.add(BOARD, parts, [])
        assert len(children(loads(data.decode()), "footprint")) == 3 + len(parts)
        with pytest.raises(ValueError, match="duplicate_reference"):
            layout.add(data, parts, [])
    with pytest.raises(ValueError, match="duplicate_reference"):
        layout.add(BOARD, [*small, small[0]], [])


@pytest.mark.parametrize(
    "update",
    [
        dict(width=0),
        dict(layer="F.Mask"),
        dict(points=[[1, 1]]),
        dict(points=[[0, 0], [0, 1e-8]]),
        dict(width=float("nan")),
    ],
)
def test_malformed_track_is_not_silently_dropped(update):
    with pytest.raises(ValueError):
        layout.add(BOARD, PARTS, [dict(TRACK, **update)])


@pytest.mark.parametrize("update", [dict(angle=45), dict(x=float("inf")), dict(nets=["/MON"])])
def test_reject_invalid_placement(update):
    with pytest.raises(ValueError):
        layout.add(BOARD, [dict(PARTS[0], **update), *PARTS[1:]], [])
