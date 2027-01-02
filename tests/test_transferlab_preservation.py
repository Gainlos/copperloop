"""Synthetic KiCad 10 tree mutations. No board data or native tools required."""

import json
from pathlib import Path

import pytest
from sexpdata import dumps, loads

from copperloop.transferlab.preservation import compare

BASE = """
    (version 20260206)
    (setup (pad_to_mask_clearance 0))
    (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
    (gr_rect (start 0 0) (end 12 8) (layer "Edge.Cuts") (uuid "outline"))
    (footprint "Basic:R" (at 1 2) (uuid "r") (pad "1" smd rect (net "/A")))
    (via (at 5 5) (size 0.6) (drill 0.3) (uuid "hole"))
    (segment (start 1 1) (end 5 1) (width 0.2) (layer "F.Cu") (uuid "trace"))
    (zone (net "") (layer "F.Cu") (keepout (tracks not_allowed)) (uuid "keep"))
"""
BOX = [(0, 0), (1, 0), (1, 1), (0, 1)]


def _fill(points, layer="F.Cu"):
    values = " ".join(f"(xy {x} {y})" for x, y in points)
    return f'(filled_polygon (layer "{layer}") (pts {values}))'


def _zone(fills, net="/A", clearance=0.2):
    return (
        f'(zone (net "{net}") (layers "F.Cu" "B.Cu") (connect_pads (clearance {clearance})) '
        f"(polygon (pts (xy 0 0) (xy 12 0) (xy 12 8) (xy 0 8))) {fills})"
    )


def _board(*rows, base=BASE):
    return loads(f"(kicad_pcb {base} {' '.join(rows)})")


def test_preserved_even_after_top_level_reordering_and_permitted_additions():
    old = _board(_zone(_fill(BOX)))
    new = _board(
        _zone(_fill(BOX)),
        '(segment (start 5 1) (end 6 1) (uuid "new_trace"))',
        '(via (at 6 1) (uuid "new_via"))',
        '(footprint "Lib:Test" (at 6 1) (uuid "new_part"))',
    )
    new[1:] = list(reversed(new[1:]))
    snapshots = dumps(old), dumps(new)
    result = compare(old, new)
    assert result["passed"] and all(result["checks"].values())
    assert result["added"] == {"segment": 1, "via": 1, "footprint": 1}
    assert result["removed"] == {}
    assert (dumps(old), dumps(new)) == snapshots
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert compare(old, old)["passed"]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("(version 20260206)", "(version 20260207)"),
        ("pad_to_mask_clearance 0", "pad_to_mask_clearance 0.1"),
        ('"B.Cu" signal', '"B.Cu" power'),
        ("end 12 8", "end 12 9"),
        ("at 1 2", "at 1 3"),
        ('(net "/A")', '(net "GND")'),
        ("drill 0.3", "drill 0.4"),
        ("width 0.2", "width 0.25"),
        ("tracks not_allowed", "tracks allowed"),
    ],
)
def test_existing_objects_and_keepouts_cannot_move_or_change(a, b):
    result = compare(_board(), _board(base=BASE.replace(a, b)))
    assert not result["passed"] and result["removed"]
    assert not result["checks"]["original_objects"]


@pytest.mark.parametrize(
    "row",
    [
        '(zone (net "GND") (layer "F.Cu"))',
        '(rule_area (layer "B.Cu"))',
        '(gr_line (start 1 1) (end 5 5) (layer "Edge.Cuts"))',
        '(footprint "Bad" (fp_line (layer "Edge.Cuts")))',
        '(footprint "Bad" (zone (net "GND")))',
        '(segment (uuid "trace") (start 3 3))',
        '(via (at 5 5) (size 0.6) (drill 0.3) (uuid "hole"))',
        '(unrecognized (property "bad"))',
    ],
)
def test_no_unrecognized_additions_duplicate_ids_or_embedded_board_edits(row):
    result = compare(_board(), _board(row))
    assert not result["passed"] and not result["checks"]["allowed_additions"]


def test_ground_fill_is_exempt_but_not_its_definition_or_other_ground_like_names():
    old = _board(_zone(_fill(BOX), "GND"))
    assert compare(old, _board(_zone("", "GND")))["passed"]
    changed = compare(old, _board(_zone("", "GND", 0.21)))
    assert not changed["passed"] and not changed["checks"]["zone_definitions"]
    for name in ("/GND", "GND2", "gnd"):
        report = compare(_board(_zone(_fill(BOX), name)), _board(_zone("", name)))
        assert not report["passed"]
        (row,) = report["copper"]
        assert row["removed_mm2"] == 1 and row["new"]["components"] == 0
        assert row["hausdorff_mm"] is None


def test_loss_and_identical_area_exchange_are_both_rejected():
    full = _board(_zone(_fill(BOX)))
    clipped = [(0, 0), (0.909948, 0), (0.909948, 1), (0, 1)]
    result = compare(full, _board(_zone(_fill(clipped))))
    (row,) = result["copper"]
    assert not result["passed"] and row["removed_mm2"] == pytest.approx(0.090052)
    assert row["topology_ok"] and not row["area_ok"] and not row["boundary_ok"]
    shifted = [(x + 0.1, y) for x, y in BOX]
    result = compare(full, _board(_zone(_fill(shifted))))
    (row,) = result["copper"]
    assert not result["passed"] and row["old_mm2"] == pytest.approx(row["new_mm2"])
    assert row["xor_mm2"] == pytest.approx(0.2)


def test_sub_nm_boundary_noise_is_bounded_by_both_tolerances():
    def shift(dx, length):
        def slab(x):
            return _board(_zone(_fill([(0, 0), (1 + x, 0), (1 + x, length), (0, length)])))

        return compare(slab(0), slab(dx))

    small = shift(3.192e-8, 0.07)
    assert small["passed"]
    assert small["copper"][0]["xor_mm2"] == pytest.approx(2.2344e-9, abs=1e-16)
    long = shift(3.192e-8, 1)
    assert not long["passed"] and long["checks"]["non_ground_boundary"]
    assert not long["checks"]["non_ground_area"]
    thin = shift(1.0e-6, 0.001)
    assert not thin["passed"] and thin["checks"]["non_ground_area"]
    assert not thin["checks"]["non_ground_boundary"]


def test_fractured_hole_and_island_reordering():
    # A doubled bridge to a cutout, an independent island inside, both reoriented.
    ring = [(0, 0), (0.2, 0.2), (0.2, 0.8), (0.8, 0.8), (0.8, 0.2), (0.2, 0.2), *BOX]
    island = [(0.4, 0.4), (0.6, 0.4), (0.6, 0.6), (0.4, 0.6)]
    old = _board(_zone(_fill(ring) + _fill(island)))
    same = _board(_zone(_fill(island[::-1]) + _fill(ring[::-1])))
    r = compare(old, same)
    assert r["passed"]
    (row,) = r["copper"]
    assert row["old_mm2"] == pytest.approx(0.68)
    assert row["old"] == dict(components=2, holes=1, holes_per_component=[0, 1])
    assert row["hausdorff_mm"] == 0.0
    changed = compare(old, _board(_zone(_fill(BOX))))
    assert not changed["passed"] and not changed["checks"]["non_ground_topology"]


def test_sliver_split_fails_topology_even_when_area_and_distance_pass():
    # Isolated tiny copper fragment just outside the edge.
    tiny = [(1 + 1e-8, 0.2), (1 + 2e-8, 0.2), (1 + 2e-8, 0.21), (1 + 1e-8, 0.21)]
    result = compare(_board(_zone(_fill(BOX))), _board(_zone(_fill(BOX) + _fill(tiny))))
    assert not result["passed"]
    assert result["checks"]["non_ground_area"] and result["checks"]["non_ground_boundary"]
    assert not result["checks"]["non_ground_topology"]


def test_net_and_layer_groups_are_not_combined():
    old = _board(_zone(_fill(BOX), "/A"), _zone("", "/B"))
    for other in (
        _board(_zone("", "/A"), _zone(_fill(BOX), "/B")),
        _board(_zone(_fill(BOX, "B.Cu"), "/A"), _zone("", "/B")),
    ):
        result = compare(old, other)
        assert not result["passed"] and not result["checks"]["non_ground_keys"]
        assert result["checks"]["zone_definitions"]
        assert len(result["copper"]) == 2


@pytest.mark.parametrize(
    "bad",
    [
        "file.kicad_pcb",
        Path("file.kicad_pcb"),
        None,
        {},
        [],
        _board(_zone(_fill([(0, 0)]))),
        _board(_zone(_fill([(0, 0), (1, 1), (0, 1), (1, 0)]))),
    ],
)
def test_require_parsed_board_and_measurable_fills(bad):
    with pytest.raises(ValueError):
        compare(_board(), bad)
