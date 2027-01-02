import json

import pytest

from copperloop.veloboard.shadow import inspect


def trace(code, side, x1, y1, x2, y2):
    return f'(segment (start {x1} {y1})(end {x2} {y2})(layer "{side}.Cu")(width 0.2)(net {code}))'


def board(extra="", shape=None):
    if shape is None:
        shape = "".join(
            f'(filled_polygon (layer "B.Cu")(pts (xy {a} -1)(xy {b} -1)(xy {b} 10)(xy {a} 10)))'
            for a, b in [(-1, 4), (6, 12)]
        )
    return f"""(kicad_pcb (version 20241229)
      (net 1 "GND")(net 2 "SW")(net 3 "SWL")(net 4 "BST")(net 5 "CTRL")(net 6 "POWER")
      {trace(2, "F", 0, 0, 10, 0)}
      {trace(3, "F", 0, 4, 10, 4)}
      {trace(4, "F", 0, 6, 3, 6)}
      (zone (net 1)(net_name "GND")(layer "B.Cu"){shape})
      {extra})""".encode()


def test_gap_and_orthogonal_crossing():
    result = inspect(board(trace(5, "B", 5, -0.5, 5, 5)))
    assert json.loads(json.dumps(result)) == result
    for n, y in (("SW", 0), ("SWL", 4)):
        row = result[n]
        assert (row["length_mm"], row["gap_mm"], row["back_mm"], row["vias"]) == (10, 2, 0, 0)
        assert row["crossings"] == {"CTRL": [[5, y]]}
        assert row["overlap_mm2"] == {"CTRL": 0.04}
    assert result["BST"]["gap_mm"] == 0


def test_area_without_centerline_crossing():
    row = inspect(board(trace(5, "B", 4.5, 4.15, 5.5, 4.15)))["SWL"]
    assert not row["crossings"]
    assert 0.05 < row["overlap_mm2"]["CTRL"] < 0.06


def test_back_segment_and_coplanar_exclusion():
    back = trace(4, "B", 3, 6, 6, 6)
    plane = '(zone (net 1)(net_name "GND")(layer "F.Cu")(filled_polygon (layer "F.Cu")(pts(xy 0 4)(xy 5 4)(xy 5 9)(xy 0 9))))'
    via = "(via (at 3 6)(net 4))"
    row = inspect(
        board(back + plane + via + trace(5, "F", 4, 5, 4, 7) + trace(6, "B", 4.5, 5, 4.5, 7))
    )["BST"]
    assert (row["length_mm"], row["back_mm"], row["gap_mm"], row["vias"]) == (6, 3, 1, 1)
    assert row["crossings"] == {"CTRL": [[4, 6]]}


def test_collinear_and_split_vertex():
    a = trace(5, "B", 4.2, 4, 5.8, 4)
    b = trace(6, "B", 4.5, 3, 4.5, 4) + trace(6, "B", 4.5, 4, 4.5, 5)
    row = inspect(board(a + b))["SWL"]
    assert row["crossings"] == {"CTRL": [[4.2, 4], [5.8, 4]], "POWER": [[4.5, 4]]}


def test_cutouts_linked_by_doubled_slits():
    shell = '(filled_polygon (layer "B.Cu")(pts(xy -1 -1)(xy -1 4)(xy 4 4)(xy 4 3)(xy 6 3)(xy 6 5)(xy 4 5)(xy 4 4)(xy -1 4)(xy -1 8)(xy 11 8)(xy 11 -1)))'
    row = inspect(board(shape=shell))
    assert row["SWL"]["gap_mm"] == 2
    assert row["SW"]["gap_mm"] == 0


@pytest.mark.parametrize(
    "raw",
    [
        board(shape=""),
        board("(arc (net 2))"),
        board('(net 7 "SW")'),
        board(trace(5, "In1", 3, 0, 3, 1)),
        board(trace(7, "B", 1, 2, 3, 4)),
    ],
)
def test_reject_incomplete_or_unsupported_board(raw):
    with pytest.raises(ValueError):
        inspect(raw)
