"""The public participant depends only on its supplied table and synthetic bench."""

import json
from math import exp

import pytest

from copperloop.filterbench import participant


def table(*entries):
    return {
        mpn: dict(mpn=mpn, uf=uf, lifecycle=status, distributor="Active")
        for mpn, uf, status in entries
    }


def test_boundaries_and_their_limiting_corners():
    report = participant.select({})
    assert report["corner_count"] == 32
    assert report["selected"] is None
    lo, hi = report["nominal_window_uf"]
    assert lo < hi
    for name, uf in (("ripple", lo), ("settling", hi)):
        c = report["limiting_corners"][name]
        rs = 10_000 * c["r8_factor"] + c["source_ohm"]
        rp = 2490 * c["r11_factor"]
        if c["load_ohm"]:
            rp = rp * c["load_ohm"] / (rp + c["load_ohm"])
        tau = uf * 1e-6 * c["c_factor"] / (1 / rs + 1 / rp)
        if name == "settling":
            assert 1 - exp(-0.015 / tau) == pytest.approx(0.95)
        else:
            # Iterate the high and low phases from rest, without using the inverse formula.
            hold = exp(-25e-6 / tau)
            level = 3.3 * rp / (rs + rp)
            low = 0
            for _ in range(6000):
                high = level + (low - level) * hold
                low = high * hold
            assert 1000 * (high - low) == pytest.approx(3.6)
    options = table(("lo", lo * 0.999, "Production"), ("hi", hi * 1.001, "Production"))
    rejected = participant.select(options)
    assert rejected["selected"] is None and rejected["reason"] == "no_feasible_nominal_value"
    assert {r["failed"][0] for r in rejected["ranking"]} == {"ripple", "settling"}


def test_identical_nominal_values_and_status_are_separate():
    options = table(("z", 1.73, None), ("a", 1.73, None), ("M", 1.73, "Production (NRND)"))
    first = participant.select(options)
    assert first == participant.select(dict(reversed(list(options.items()))))
    assert json.loads(json.dumps(first, allow_nan=False)) == first
    assert first["selected"] == "a" and len(first["ranking"]) == 1
    assert "manufacturer_lifecycle_unconfirmed" in first["review_reasons"]
    assert first["requires_review"] and not first["production_approved"]
    assert first["ranking"][0]["parts"][-1]["nrnd"]
    options["z"]["lifecycle"] = "Production"
    options["z"]["tolerance_pct"] = 50  # The aggregate factor already covers variation.
    preferred = participant.select(options)
    assert preferred["selected"] == "z" and not preferred["procurement_verified"]
    assert "manufacturer_lifecycle_unconfirmed" not in preferred["review_reasons"]
    assert preferred["ranking"][0]["failed"] == []


def test_only_nrnd_or_out_of_window_requires_operator():
    options = table(("old", 1.71, "Production (NRND)"), ("large", 4.1, "Production"))
    result = participant.select(options)
    assert not result["ranking"][0]["failed"]
    assert result["selected"] is None and result["reason"] == "no_eligible_lifecycle"
    assert "no_eligible_lifecycle" in result["review_reasons"]


def test_constraint_changes_recompute_window_and_block_unfixable_gain(monkeypatch):
    options = table(("a", 1.65, "Production"), ("b", 1.97, "Production"))
    initial = participant.select(options)
    assert initial["selected"] == "a"
    monkeypatch.setattr(participant, "FREQUENCY", 16000)
    tighter = participant.select(options)
    assert tighter["selected"] == "b"
    assert tighter["nominal_window_uf"][0] > initial["nominal_window_uf"][0]
    monkeypatch.setattr(participant, "R11", 1800)
    blocked = participant.select(options)
    assert blocked["nominal_window_uf"] is blocked["selected"] is None
    assert all("gain" in row["failed"] for row in blocked["ranking"])


@pytest.mark.parametrize("uf", [None, True, 0, float("nan")])
def test_invalid_capacitance_is_not_ranked(uf):
    with pytest.raises(ValueError, match="invalid_catalogue_item"):
        participant.select(table(("part", uf, None)))
