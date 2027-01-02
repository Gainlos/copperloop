"""Only synthetic data crosses the footprint adapter in unit tests."""

from hashlib import sha256

import pytest
from sexpdata import loads

from copperloop.board import child, children
from copperloop.extension import footprints

BOARD = b"""(kicad_pcb (version 20260206)
    (footprint "Example_A:Part-1.0" (at 10 10 90) (layer "F.Cu") (uuid "placement")
        (path "/symbol") (property "Reference" "T1" (at 0 2 90) (uuid "reference"))
        (property "Value" "placed" (at 0 -2 180) (uuid "value"))
        (fp_line (start 0 0) (end 0 1) (uuid "shape"))
        (fp_text user "txt" (at 0 0 270) (uuid "text"))
        (pad "1" smd rect (at 0 1) (size 1 2) (net "/X") (uuid "pad")))
    (footprint "Example_A:Part-1.0" (at 13 14) (layer "F.Cu")
        (property "Reference" "T2" (at 0 1)) (pad "1" smd rect (at 0 3)))
    (footprint "Example_A:Small" (at 7 12) (layer "F.Cu")
        (property "Reference" "T3" (at 0 1)))
    (footprint "Other.1:Square" (at 22 10) (layer "F.Cu")
        (property "Reference" "T4" (at 0 1))))"""


def _fixture(monkeypatch, data):
    monkeypatch.setattr(footprints, "BOARD_SHA256", sha256(data).hexdigest())
    monkeypatch.setattr(footprints, "_MASTERS", ("T1", "T3", "T4"))


def test_source_must_match_exactly_before_parsing(monkeypatch):
    for invalid in (b"\xff", BOARD):
        with pytest.raises(ValueError, match="unexpected_footprint_source"):
            footprints.libraries(invalid)
    _fixture(monkeypatch, BOARD)
    for changed in (BOARD + b"\n", BOARD.replace(b"placed", b"changed"), bytearray(BOARD)):
        with pytest.raises(ValueError, match="unexpected_footprint_source"):
            footprints.libraries(changed)


def test_project_relative_paths_and_selected_master_local_coordinates(monkeypatch):
    _fixture(monkeypatch, BOARD)
    data = footprints.libraries(BOARD)
    assert data == footprints.libraries(BOARD)
    assert data.keys() == {
        "Example_A.pretty/Part-1.0.kicad_mod",
        "Example_A.pretty/Small.kicad_mod",
        "Other.1.pretty/Square.kicad_mod",
        "fp-lib-table",
    }
    table = loads(data["fp-lib-table"].decode())
    assert [child(lib, "uri")[1] for lib in children(table, "lib")] == [
        "${KIPRJMOD}/Example_A.pretty",
        "${KIPRJMOD}/Other.1.pretty",
    ]
    raw = data["Example_A.pretty/Part-1.0.kicad_mod"]
    assert all(token not in raw for token in (b"(uuid ", b"(net ", b"(path ", b"placed"))
    fp = loads(raw.decode())
    assert not children(fp, "at")
    reference, value = children(fp, "property")
    assert (reference[2], value[2]) == ("REF**", "Part-1.0")
    assert child(reference, "at")[1:] == [0, 2, 0]
    assert child(value, "at")[1:] == [0, -2, 90]
    assert child(child(fp, "fp_text"), "at")[1:] == [0, 0, 180]
    pad = child(fp, "pad")
    assert child(pad, "at")[1:] == [0, 1, 270]
    assert child(pad, "size")[1:] == [1, 2]
    assert child(child(fp, "fp_line"), "end")[1:] == [0, 1]


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (BOARD.replace(b"Other.1:Square", b"Other:../escape"), "invalid_footprint_name"),
        (BOARD.replace(b"F.Cu", b"B.Cu"), "unexpected_template_layer"),
        (BOARD.replace(b"Part-1.0", b"Alternate", 1), "incomplete_footprint_coverage"),
    ],
)
def test_reject_unusable_comparison_library(monkeypatch, data, reason):
    _fixture(monkeypatch, data)
    with pytest.raises(ValueError, match=reason):
        footprints.libraries(data)
