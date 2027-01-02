"""Hand-checkable circuits on a deliberately artificial, non-production grid."""

import json
import math

import pytest

from copperloop.bench.probe import measure

CUTS = [0.05, 0.15, 0.25]
DESIGN = ["shunt", 1, 3, 4, 300]


def fixture():
    return {
        "fixture": {
            "name": "synthetic",
            "driver": [1, 3],
            "legacy_k": [1, 3],
            "adc_k": [3, 5],
            "adc_pf": [190, 210],
            "min_high": 0.29,
            "max_high": 0.4,
            "decoded_gap": 0.08,
            "fault_ua": 1100,
            "legacy_shift": 0.6,
            "pulse_us": 0.8,
            "max_excursion": 0.2,
            "sample_us": 1.6,
            "residual": 0.002,
            "adc_error": 0.005,
        },
        "supply_v": [0.5, 1.5],
        "res_scale": [0.9, 1.1],
        "cap_scale": [0.9, 1.1],
        "resistors_k": [1, 3, 4],
        "capacitors_pf": [300],
        "shapes": ["shunt", "isolated"],
        "mode": "joint",
        "budget": 1,
        "sites": {"A": [[1, 500]]},
    }


@pytest.mark.parametrize(
    "shape,step,tau,current,movement",
    [("shunt", 0.1, 0.8, 1000, 0.5), ("isolated", 1 / 14, 16 / 7, 187.5, 3 / 16)],
)
def test_four_states_and_both_clamped_rails(shape, step, tau, current, movement):
    # Both unloaded pins have Vth=bit/2 and Rth=1. The shunt port is
    # 1 kΩ with open 11 voltage 3/8. The isolated port is 16/3 kΩ with 1/2.
    raw = measure(fixture(), [shape, *DESIGN[1:]], CUTS, 500, "nominal")
    assert raw["corners"] == 1
    assert raw["bands"] == [[round(k * step, 9)] * 2 for k in range(4)]
    values = {
        "span": 3 * step,
        "headroom": 1 - 3 * step,
        "gap": step - 0.014,
        "fault": current,
        "legacy": movement,
        "glitch": 3 * step * (1 - math.exp(-0.8 / tau)),
        "settle": 3 * step * math.exp(-1.6 / tau),
    }
    assert raw["metrics"] == {k: round(v, 9) for k, v in values.items()}
    assert raw == json.loads(json.dumps(raw, allow_nan=False))


def test_independent_extremes_and_fixed_cut_failure():
    base = fixture()
    raw = measure(base, DESIGN, CUTS, 500, "endpoints")
    assert raw["corners"] == 2048
    assert raw["bands"][0] == [0.0, 0.0]
    # Maximum fault at both drives low, both GPIO/pull resistances
    # minimum, three added resistors minimum and supply maximum.
    assert raw["metrics"]["fault"] == round(1500 * (1 / 1.4 + 1 / 3.2 + 1 / 3.6), 9)
    for i, (lo, hi) in enumerate(raw["bands"][1:], 1):
        assert lo < i / 10 < hi
    assert {"gap", "fault", "thresholds"} <= set(raw["failures"])
    assert raw["metrics"]["gap"] == pytest.approx(
        min(b[0] - a[1] for a, b in zip(raw["bands"][:-1], raw["bands"][1:], strict=True)) - 0.014,
        abs=2e-9,
    )


def test_decision_before_rounding_and_dynamic_monotonicity():
    base = fixture()
    nominal = measure(base, DESIGN, CUTS, 500, "nominal")
    assert nominal["failures"] == ["settle"]
    base["fixture"]["min_high"] = 0.3000000001
    shifted = measure(base, DESIGN, [0.046, 0.15, 0.25], 500, "nominal")
    assert shifted["metrics"] == nominal["metrics"]
    assert shifted["failures"] == ["span", "settle", "thresholds"]
    slower = measure(base, DESIGN, CUTS, 600, "nominal")
    assert slower["bands"] == nominal["bands"]
    assert slower["metrics"]["glitch"] < nominal["metrics"]["glitch"]
    assert slower["metrics"]["settle"] > nominal["metrics"]["settle"]


@pytest.mark.parametrize(
    "override",
    [
        {"scope": "adaptive"},
        {"extra_pf": True},
        {"extra_pf": -1},
        {"extra_pf": 2.5},
        {"thresholds": [0.2, 0.2, 0.3]},
        {"thresholds": [0.2, 0.3, math.nan]},
        {"design": ["shunt", True, 3, 4, 300]},
        {"design": ["parallel", 1, 3, 4, 300]},
        {"design": ["shunt", 1, 3, 4, 123]},
    ],
)
def test_bad_request(override):
    args = {
        "spec": fixture(),
        "design": DESIGN,
        "thresholds": CUTS,
        "extra_pf": 500,
        "scope": "nominal",
    }
    with pytest.raises(ValueError):
        measure(**(args | override))
