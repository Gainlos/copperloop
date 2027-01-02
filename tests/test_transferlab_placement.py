"""Geometry-only search on invented layouts without a source cache or simulator."""

import json

import pytest

from copperloop.transferlab import placement


def _zone(net, layer, rect):
    x, y, right, bottom = rect
    return f"""(zone (net "{net}") (layer "{layer}")
    (filled_polygon (layer "{layer}")
      (pts (xy {x} {y}) (xy {right} {y}) (xy {right} {bottom}) (xy {x} {bottom}))))"""


def _pcb(extra="", ground=(1, 1, 39, 29)):
    fill = _zone("GND", "B.Cu", ground) if ground else ""
    return f"""(kicad_pcb (version 20260206)
      (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
      (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))
      {fill} {extra})""".encode()


def _track(net, x, y, layer="B.Cu"):
    return (
        f'(segment (net "{net}") (layer "{layer}") (width 0.2) (start {x} {y}) (end {x + 2} {y}))'
    )


def test_target_translation_moves_geometry_without_changing_the_strategy():
    a = placement.solve(_pcb(_track("/BLUE", 11, 13)), ["/BLUE"])
    b = placement.solve(_pcb(_track("other", 15, 19)), ["other"])
    assert a == json.loads(json.dumps(a, allow_nan=False))
    first, second = a["channels"][0], b["channels"][0]
    assert not first["via"] and not second["via"]
    assert first["stub"] is None and first["bends"] == []
    assert set(first) == {"origin", "sign", "tap", "via", "stub", "bends"}
    for k in ("tap", "origin"):
        assert second[k][:2] == [first[k][0] + 4, first[k][1] + 6]
    assert first["sign"] == second["sign"]


def test_front_only_target_requires_new_via_but_never_in_protected_copper():
    track = _track("INPUT", 12, 14, "F.Cu")
    output = placement.solve(_pcb(track), ["INPUT"])
    cell = output["channels"][0]
    assert cell["via"] and cell["stub"] is None
    assert cell["tap"][1] == 14 and 12 <= cell["tap"][0] <= 14
    blocked = placement.solve(_pcb(track + _zone("RAIL", "F.Cu", (8, 8, 19, 19))), ["INPUT"])
    assert blocked["channels"] is None and blocked["stats"]["status"] == "no_layout"


def test_a_rotated_resistor_pad_can_supply_a_front_stub():
    fp = """(footprint "Resistor_SMD:Toy" (layer "F.Cu") (at 15 12 -90)
         (pad "1" smd rect (at 1 0 270) (size 0.8 0.9) (layers "F.Cu") (net "IN")))"""
    cell = placement.solve(_pcb(fp), ["IN"])["channels"][0]
    assert cell["via"] and cell["stub"] == [15, 13]


def test_offset_ground_island_requires_bend_and_bounded_grid_search():
    pcb = _pcb(_track("INPUT", 8, 9), ground=(21, 16, 30, 21))
    result = placement.solve(pcb, ["INPUT"])
    cell = result["channels"][0]
    stats = result["stats"]
    assert cell["bends"] and stats["work"]["bent"] > 0
    assert stats["work"]["grid"] > 0
    assert 21 < cell["origin"][0] < 30 and 16 < cell["origin"][1] < 21
    assert stats["used"] == sum(stats["work"].values())
    assert placement.solve(pcb, ["INPUT"], budget=stats["used"])["channels"] == result["channels"]
    for cap in (0, 1, 100, stats["used"] - 1):
        limited = placement.solve(pcb, ["INPUT"], budget=cap)
        assert limited["channels"] is None
        assert limited["stats"]["status"] == "budget_exhausted"
        assert limited["stats"]["used"] == sum(limited["stats"]["work"].values()) <= cap


def test_two_channels_are_jointly_checked_and_follow_the_requested_net_order():
    pcb = _pcb(_track("A", 9, 10) + _track("B", 18, 15))
    result = placement.solve(pcb, ["B", "A"])
    assert [c["tap"][1] for c in result["channels"]] == [15, 10]
    stats = result["stats"]
    left, right = stats["choices"]
    assert stats["work"]["joint"] == left["placements"] * right["placements"]
    assert result == placement.solve(pcb, ["B", "A"])
    assert placement.solve(pcb, ["A", "MISSING"])["channels"] is None


def test_keepout_blocks_placement_and_missing_fill_never_counts_as_free_space():
    signal = _track("X", 10, 12)
    keepout = """(zone (layer "B.Cu") (keepout (tracks not_allowed))
      (polygon (pts (xy 0 0) (xy 40 0) (xy 40 30) (xy 0 30))))"""
    blocked = placement.solve(_pcb(signal + keepout), ["X"])
    assert blocked["channels"] is None and blocked["stats"]["status"] == "no_layout"
    missing = placement.solve(_pcb(signal, ground=None), ["X"])
    assert missing["channels"] is None and missing["stats"]["status"] == "no_ground_mask"


@pytest.mark.parametrize(
    "sources,budget",
    [
        (["A"], -1),
        (["A"], True),
        (["A"], 2_000_000),
        ([], 10),
        (["A", "A"], 10),
        (["GND"], 10),
        (["A", "B", "C"], 10),
    ],
)
def test_invalid_search_requests(sources, budget):
    with pytest.raises(ValueError):
        placement.solve(_pcb(), sources, budget)


def test_individually_feasible_branches_cannot_share_one_tiny_island():
    pcb = _pcb(_track("A", 8, 9) + _track("B", 12, 14), ground=(21, 16, 27, 19.5))
    result = placement.solve(pcb, ["A", "B"])
    assert all(group["placements"] > 0 for group in result["stats"]["choices"])
    assert result["channels"] is None
    assert result["stats"]["status"] == "channel_conflict"
