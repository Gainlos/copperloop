"""Public solver tests use synthetic masks, tracks and pad patterns only."""

import json
import math

import pytest

from copperloop.extension import schema, solver


def _board(x=120, y=112, *, extra="", pad_half_pitch=0.7):
    # Place the mask on one side of the two source endpoints, away from the
    # example land patterns. The search has to derive connection coordinates.
    templates = ""
    for i, ref in enumerate(("R101", "C101")):
        templates += f"""(footprint "{schema.footprint(ref)}" (at {112 + 5 * i} 104)
          (pad "1" smd rect (at {-pad_half_pitch} 0) (size 1 1))
          (pad "2" smd rect (at {pad_half_pitch} 0) (size 1 1)))"""
    return f"""(kicad_pcb {templates}
        (segment (net "/LED_PWM") (layer "F.Cu") (width 0.3)
          (start {x} {y}) (end {x + 5} {y}))
        (zone (net "GND") (filled_polygon (layer "F.Cu") (pts
          (xy {x - 16} {y + 1}) (xy {x + 18} {y + 1}) (xy {x + 18} {y + 8}) (xy {x - 16} {y + 8}))))
        {extra})""".encode()


def test_uncoupled_source_matches_scalar_step_and_periodic_solution():
    r, c, load = 51_000, 95e-9, 1e6
    gain, residue, ripple = solver._estimate(r, c, 0, load, (1, 1))
    dc = load / (load + r)
    tau = c / (1 / r + 1 / load)
    half_period_decay = math.exp(-25e-6 / tau)
    assert gain[1] == pytest.approx(dc)
    assert residue[1] == pytest.approx(math.exp(-0.022 / tau))
    assert ripple[1] == pytest.approx(3.3 * dc * (1 - half_period_decay) / (1 + half_period_decay))


def test_shared_source_sags_under_load_and_extreme_resistors_are_rejected():
    r, c, load = 65_000, 95e-9, 1e6
    gain, _, _ = solver._estimate(r, c, 100, load, (0.99, 0.8))
    lower = 1 / (1 / 2490 + 1 / 1e6)
    scale = 1 / (1 + 100 / (10_000 + lower) + 100 / (0.99 * r + load))
    assert gain[1] == pytest.approx(scale * load / (0.99 * r + load))
    assert gain[0] == pytest.approx(scale * lower / (10_000 + lower))
    assert solver._domain(20_000) is None  # excessive current during a probe short
    assert solver._domain(1_000_000) is None  # too much DC attenuation


def test_budget_counts_each_domain_estimate_and_placement():
    board = _board()
    result = solver.solve(board)
    assert result == solver.solve(board)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    stats = result["stats"]
    assert stats["status"] == "proposed"
    assert stats["corners"] == 9
    assert stats["resistors"] == len(schema.RESISTORS)
    assert stats["used"] == stats["resistors"] + stats["rc_pairs"] + stats["layout_trials"]
    assert stats["wire"] == schema.validate(**result["design"])
    assert stats["wire"]["segments"] <= 50 and stats["wire"]["length_mm"] <= 65
    assert solver.solve(board, stats["used"])["design"] == result["design"]
    for limit in (0, 1, stats["used"] - 1):
        trial = solver.solve(board, limit)
        assert trial["design"] is None
        assert trial["stats"]["used"] == limit
        assert trial["stats"]["status"] == "budget_exhausted"


@pytest.mark.parametrize("budget", [-1, False, 1.2])
def test_bad_budget_is_not_coerced(budget):
    with pytest.raises(ValueError, match="invalid_budget"):
        solver.solve(_board(), budget)


def test_shifted_input_tracks_and_adjusted_pad_pitch_move_the_solution():
    original = solver.solve(_board())
    moved = solver.solve(_board(128, 117, pad_half_pitch=0.9))
    assert moved["stats"]["tap_mm"] == [128, 117]
    (resistor, probe, capacitor) = moved["design"]["parts"]
    for new, old in zip(moved["design"]["parts"], original["design"]["parts"], strict=True):
        assert new["y"] == old["y"] + 5
        assert new["value"] == old["value"]
    pwm, monitor = moved["design"]["tracks"]
    sign = -1 if resistor["angle"] == 180 else 1
    assert pwm["points"][0] == [128, 117]
    assert pwm["points"][1] == pytest.approx([resistor["x"] - sign * 0.9, resistor["y"]])
    assert monitor["points"][0][0] == pytest.approx(resistor["x"] + sign * 0.9)
    assert monitor["points"][1] == [probe["x"], probe["y"]]
    assert monitor["points"][2][0] == pytest.approx(capacitor["x"] - sign * 0.9)


def test_obstacles_force_a_different_tap_and_row_direction():
    blocker = '(segment (net "B") (start 119 112.8) (end 121 112.8) (layer "F.Cu") (width 0.2))'
    label = '(gr_text "reserved" (at 118 115) (layer "F.SilkS"))'
    shifted = solver.solve(_board(extra=blocker))
    assert shifted["stats"]["tap_mm"] == [125, 112]
    assert shifted["stats"]["rejected"]["blocked_escape"] > 0
    mirrored = solver.solve(_board(extra=label))
    assert mirrored["stats"]["rejected"]["occupied_row"] > 0
    assert mirrored["design"]["parts"][0]["angle"] == 0


def test_no_connected_candidate_by_default_when_geometry_missing():
    for partial in (_board().replace(b"/LED_PWM", b"/OTHER"), _board().replace(b"GND", b"NC")):
        result = solver.solve(partial)
        assert result["design"] is None and result["stats"]["status"] == "missing_geometry"


def test_catalogue_removal_causes_reselection_then_abstention(monkeypatch):
    board = _board()
    baseline = solver.solve(board)
    first = baseline["stats"]["estimates"]
    monkeypatch.setattr(
        schema, "RESISTORS", tuple(r for r in schema.RESISTORS if r != first["resistor"])
    )
    monkeypatch.setattr(
        schema, "CAPACITORS", tuple(c for c in schema.CAPACITORS if c != first["capacitor"])
    )
    revised = solver.solve(board)
    assert revised["stats"]["estimates"]["resistor"] != first["resistor"]
    assert revised["stats"]["estimates"]["capacitor"] != first["capacitor"]
    monkeypatch.setattr(schema, "CAPACITORS", ("1n", "1u"))
    failed = solver.solve(board)
    assert failed["design"] is None and failed["stats"]["status"] == "no_rc_pair"
