"""Synthetic board compilation and shared module geometry."""

from copy import deepcopy
from itertools import pairwise

import pytest
from sexpdata import loads

from copperloop.board import child, children
from copperloop.transferlab import board, contract

PCB = b"""(kicad_pcb (version 20260206)
  (footprint "Demo:A" (property "Reference" "RX") (pad "1" smd rect (net "A")))
  (segment (start 5 6) (end 5 8) (net "B") (layer "B.Cu"))
  (zone (net "GND") (filled_polygon (layer "B.Cu")))
  (embedded_fonts no)
)\r\n"""
SOURCES = ["A", "B"]
CELLS = [
    dict(
        origin=[8, 7, 90],
        sign=-1,
        tap=[8, 9],
        stub=[7, 9],
        via=True,
        bends=[],
        series_k=180,
        shunt_k=390,
    ),
    dict(
        origin=[15, 12, 270],
        sign=1,
        tap=[5, 8],
        stub=None,
        via=False,
        bends=[[15, 8]],
        series_k=220,
        shunt_k=560,
    ),
]


def test_back_projection_without_electrical_values_and_mirrored_pads():
    geometry = [{k: v for k, v in cell.items() if not k.endswith("_k")} for cell in CELLS]
    scene = board.geometry(SOURCES, geometry)
    assert scene == board.geometry(SOURCES, CELLS)
    assert scene["placements"] == {
        "R701": [8, 6.175, 90],
        "R702": [6, 6.175, 90],
        "TP701": [7, 3.1, 90],
        "R703": [15, 12.825, 270],
        "R704": [13, 12.825, 270],
        "TP702": [14, 15.9, 270],
    }
    assert scene["vias"] == [dict(net="A", at=[8, 9])]
    assert scene["tracks"][0] == dict(net="A", layer="F.Cu", points=[[7, 9], [8, 9]])
    assert scene["tracks"][1] == dict(net="A", layer="B.Cu", points=[[8, 9], [8, 7]])
    assert scene["tracks"][2]["points"] == [[8, 5.35], [7, 5.35], [6, 5.35]]
    assert scene["tracks"][3]["points"] == [[7, 5.35], [7, 3.1]]
    assert scene["tracks"][4] == dict(net="B", layer="B.Cu", points=[[5, 8], [15, 8], [15, 12]])


def test_append_only_and_exact_symbol_associations():
    saved = deepcopy(CELLS)
    data = board.add(PCB, SOURCES, CELLS)
    assert data == board.add(PCB, SOURCES, CELLS)
    assert data.startswith(PCB[:-3]) and data.endswith(PCB[-3:])
    assert saved == CELLS
    parsed = loads(data.decode())
    baseline = loads(PCB.decode())
    assert parsed[: len(baseline)] == baseline
    scene = board.geometry(SOURCES, CELLS)
    additions = children(parsed, "footprint")[1:]
    for fp, dev in zip(additions, contract.parts(SOURCES, CELLS), strict=True):
        ref = dev["ref"]
        assert child(fp, "layer")[1] == "B.Cu"
        assert fp[1] == dev["footprint"]
        assert child(fp, "path")[1] == "/" + contract.uid("symbol", ref)
        assert child(fp, "uuid")[1] == contract.uid("footprint", ref)
        assert child(fp, "at")[1:] == scene["placements"][ref]
        assert {p[1]: p[2] for p in children(fp, "property")} == {
            "Reference": ref,
            "Value": dev["value"],
        }
        assert [child(p, "net")[1] for p in children(fp, "pad")] == dev["nets"]
        if ref.startswith("TP"):
            assert child(child(fp, "pad"), "layers")[1:] == ["B.Cu", "B.Mask"]
            assert "exclude_from_bom" in map(str, child(fp, "attr")[1:])
    segments = children(parsed, "segment")[1:]
    expected = [
        (t["net"], t["layer"], a, b) for t in scene["tracks"] for a, b in pairwise(t["points"])
    ]
    assert [
        (child(s, "net")[1], child(s, "layer")[1], child(s, "start")[1:], child(s, "end")[1:])
        for s in segments
    ] == expected
    assert all(child(s, "width")[1] == 0.2 for s in segments)
    via = child(parsed, "via")
    assert child(via, "layers")[1:] == ["F.Cu", "B.Cu"]
    assert child(via, "size")[1] == 0.6 and child(via, "drill")[1] == 0.3
    assert child(via, "at")[1:] == [8, 9]
    objects = [
        *additions,
        *segments,
        via,
        *[item for fp in additions for item in fp[2:] if children(item, "uuid")],
    ]
    assert len({child(obj, "uuid")[1] for obj in objects}) == len(objects)
    with pytest.raises(ValueError, match="duplicate_board_reference"):
        board.add(data, SOURCES, CELLS)
    with pytest.raises(ValueError, match="duplicate_board_net"):
        board.add(PCB.replace(b'"B"', b'"/PROBE1"'), SOURCES, CELLS)


def test_front_library_is_independent_of_any_proposal():
    assets = board.libraries()
    assert assets.keys() == {
        "CopperLoop.pretty/R0603.kicad_mod",
        "CopperLoop.pretty/TP15.kicad_mod",
    }
    for filename, raw in assets.items():
        module = loads(raw.decode())
        assert child(module, "layer")[1] == "F.Cu"
        assert not children(module, "at") and not children(module, "path")
        assert all(not children(p, "net") for p in children(module, "pad"))
        if "TP15" in filename:
            pad = child(module, "pad")
            assert child(pad, "size")[1:] == [1.5, 1.5]
            assert child(pad, "layers")[1:] == ["F.Cu", "F.Mask"]
        else:
            assert [child(p, "at")[1] for p in children(module, "pad")] == [-0.825, 0.825]
    assets.clear()
    assert len(board.libraries()) == 2


@pytest.mark.parametrize(
    "patch",
    [
        {"tap": [8, 7]},
        {"via": False},
        {"sign": 0},
        {"origin": [8, 7, 45]},
        {"tap": [float("nan"), 8]},
    ],
)
def test_reject_geometry_that_cannot_be_emitted(patch):
    with pytest.raises(ValueError):
        board.add(PCB, ["A"], [CELLS[0] | patch])
