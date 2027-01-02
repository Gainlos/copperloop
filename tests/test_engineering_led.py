"""Synthetic public kits for the K01 engineering assistant. No grading engine."""

import json
import math
from hashlib import sha256

import pytest

from copperloop.engineering import led


@pytest.fixture
def kit(tmp_path):
    part = dict(
        cents=1,
        stock=2,
        height=1000,
        cathode_side=1,
        rating_ua=2000,
        spacing=2000,
        contact_length=500,
        contact_width=500,
        saturation_a=1.5e-19,
    )
    required = dict(
        task="K01",
        boards={},
        catalogue={"X": part, "Y": part | dict(cents=2, stock=3, height=800, cathode_side=-1)},
        angles=[0, 90, 180, 270],
        placement_error=100,
        land_core_side=900,
        min_coverage_percent=85,
        budget_cents=4,
    )
    branch = dict(
        on_min_a=0.0005,
        on_max_a=0.002,
        off_max_a=1e-6,
        off_v=0.3,
        fault_max_a=0.004,
        resistor_max_w=0.02,
        rail_fraction=0.05,
        resistance_fraction=0.01,
        saturation_factors=[0.5, 2],
        temperature_c=27,
        n=2,
        series_ohm=12,
    )
    for key, x, y in (("L01", 1, 0), ("L02", 0, 1), ("L03", -1, 0)):
        board = f"""(kicad_pcb
        (footprint "R" (property "Reference" "R910") (property "Value" "1k")
            (layer "F.Cu")(at 3 1)
            (pad "1" smd roundrect (net "VDD"))(pad "2" smd roundrect (net "LED")))
        (footprint "D" (property "Reference" "D910")(property "Value" "RED")
            (layer "F.Cu")(at 3 3)
            (pad "2" smd roundrect (net "LED")(at {-x} {-y})(layers "F.Cu")
                (size 1.4 1.2)(roundrect_rratio .2))
            (pad "1" smd roundrect (net "GND")(at {x} {y})(layers "F.Cu")
                (size 1.4 1.2)(roundrect_rratio .2))))""".encode()
        (tmp_path / key).mkdir()
        (tmp_path / key / "mock.kicad_pcb").write_bytes(board)
        required["boards"][key] = dict(
            rail="VDD",
            rail_v=3.3,
            height_limit=900 if key == "L02" else 1000,
            quantity=1,
            branch=branch,
            board_sha256=sha256(board).hexdigest(),
        )
    (tmp_path / "requirements.json").write_text(json.dumps(required))
    return tmp_path


def test_joint_order_and_tolerance_endpoints(kit):
    assignment = led.propose(kit)
    assert assignment == {"L01": ["X", 0], "L02": ["Y", 270], "L03": ["X", 180]}
    assert led.propose(kit) == assignment
    summary = led.check(kit, assignment)
    assert summary["status"] == "clean" and not summary["issues"]
    assert summary["cost_cents"] == summary["budget_cents"] == 4
    assert json.loads(json.dumps(summary, allow_nan=False)) == summary
    measured = summary["lots"]["L01"]["electrical"]
    assert measured["corners"] == 9
    assert measured["fault_ua"] == pytest.approx(1e6 * 3.3 * 1.05 / 990)
    assert measured["power_mw"] == pytest.approx(1000 * (3.3 * 1.05) ** 2 / 990)
    assert 0 < measured["off_ua"] < 1
    for amps, v, res, isat in (
        (measured["on_ua"][0], 3.3 * 0.95, 1010, 0.75e-19),
        (measured["on_ua"][1], 3.3 * 1.05, 990, 3e-19),
    ):
        i = amps / 1e6
        assert i * (res + 12) + 2 * 300.15 * 8.617333262145e-5 * math.log1p(
            i / isat
        ) == pytest.approx(v)


def test_stock_polarity_and_height_are_distinct(kit):
    assignment = led.propose(kit)
    assignment["L02"] = ["X", 270]
    result = led.check(kit, assignment)
    assert result["status"] == "issues"
    assert set(result["issues"]) == {"L02.polarity", "L02.height", "stock.X"}
    assert result["lots"]["L02"]["electrical"] is None
    assignment["L02"] = ["Y", 270]
    assignment["L01"] = ["Y", 180]
    assert led.check(kit, assignment)["issues"] == ["budget"]


def test_overlap_and_rating_read_from_kit(kit):
    assignment = led.propose(kit)
    path = kit / "requirements.json"
    req = json.loads(path.read_bytes())
    part = req["catalogue"]["X"]
    part.update(spacing=1650, rating_ua=100)
    path.write_text(json.dumps(req))
    item = led.check(kit, assignment)["lots"]["L01"]
    assert item["coverage_percent"] == 85 and item["tests"]["coverage"]
    assert not item["tests"]["rating"]
    part.update(spacing=1648)
    path.write_text(json.dumps(req))
    assert "L01.coverage" in led.check(kit, assignment)["issues"]
    with pytest.raises(ValueError, match="no feasible"):
        led.propose(kit)


def test_malformed_assignment_or_modified_board(kit):
    assignment = led.propose(kit)
    with pytest.raises(ValueError, match="invalid K01"):
        led.check(kit, assignment | {"L01": ["X", False]})
    path = kit / "L01/mock.kicad_pcb"
    path.write_bytes(path.read_bytes().replace(b"1k", b"220R"))
    with pytest.raises(ValueError, match="mismatch"):
        led.check(kit, assignment)
