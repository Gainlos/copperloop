"""Negative controls against changing channels, clocks, budgets or role names."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.reprobe import contract as c
from copperloop.reprobe import inventory, participant, study, verification

P = Path(__file__).resolve().parents[1] / "docs/evaluation/v64"


def synthetic():
    return {
        "CTL01-pull": [dict(series_k=270, shunt_k=560)],
        "PWR05-pull": [dict(series_k=270, shunt_k=560)],
        "PWR10-cc": [dict(series_k=220, shunt_k=1200)] * 2,
        "CTL01-cc": [dict(series_k=220, shunt_k=1200)] * 2,
    }


@pytest.mark.parametrize("arm", c.ARMS)
def test_all_isolated_modes_available(arm):
    order = c.orders(synthetic())["PWR10-cc-3"]
    answer = participant.solve_input(c.request(order, arm))
    work = answer["work"]
    assert work["used"] == work["screens"] + work["trials"] <= c.COST
    if arm in ("timing", "resistors"):
        assert answer["status"] == "review"
    else:
        assert answer["status"] == "proposed"
        assert answer["channels"][0] == order["channels"][0]
        expected = (0, False) if arm == "keep" else (2, True)
        assert c.applied(order, answer["channels"], answer["schedule"]) == expected
    if arm == "guarded":
        assert work["screens"] <= 2 and work["trials"] <= 768 * 4


def test_stage_names_and_end_times():
    for k, o in c.orders(synthetic()).items():
        assert len(o["clocks"]) == 4
        assert {w + n * t + (n - 1) * o["initial"]["gap_ns"] for w, t, n in o["clocks"]} == {
            58000 if o["kind"] == "cc" else 25000
        }
        assert c.applied(o, o["channels"], o["initial"]) == (0, False)
        assert "job" not in c.request(o, "guarded")
        assert k.startswith(o["job"])
        assert c.label(o["job"], o["channels"]).startswith(o["job"])
    with pytest.raises(ValueError):
        c.request(o, "tune")


@pytest.mark.parametrize(
    "key,bad",
    [
        ("gap_ns", 1999),
        ("wait_ns", 1000),
        ("hold_pf", 12),
        ("ron_k", True),
        ("reads", 1.0),
        ("other", 0),
    ],
)
def test_clock_tamper(key, bad):
    order = c.orders(synthetic())["CTL01-cc-2"]
    with pytest.raises(ValueError):
        c.applied(order, order["channels"], order["initial"] | {key: bad})


@pytest.mark.parametrize("index,value", [(0, 220.0), (0, 666), (1, 180)])
def test_grid_and_protected(index, value):
    order = c.orders(synthetic())["CTL01-cc-2"]
    new = order["channels"].copy()
    new[index] = new[index] | {"series_k": value}
    with pytest.raises(ValueError):
        c.applied(order, new, order["initial"])


def test_distinct_cases():
    orders = c.orders(synthetic())

    def name(order):
        return c.flight(order, order["channels"], order["initial"])

    assert len(set(map(name, orders.values()))) == 20
    for key in ("job", "active"):
        o = orders["CTL01-cc-1"]
        assert name(o) != name(o | {key: "different"})


def test_qualification_checks_family_before_reusing():
    orders = c.orders(synthetic())
    want = {k: deepcopy(v) for k, v in orders.items() if v["kind"] == "cc"}
    with pytest.raises(ValueError, match="fixture_family"):
        want["PWR10-cc-2"]["channels"][0]["series_k"] = 180
        inventory.bounds(want)


def test_bundle_is_minimal():
    assert set(study.bundle()) == {"__init__.py", "guest.py", "participant.py", "electrical.py"}


def test_omission_is_not_abstention():
    with pytest.raises(ValueError, match="decision_keys"):
        verification.choices(c.orders(synthetic()), {})


def test_strict_boundary():
    assert c.good(dict(max_error=0.05, max_kick=0.002))
    assert not c.good(dict(max_error=0.05000001, max_kick=0.002))
    assert not c.good(dict(max_error=0.05, max_kick=0.002000001))
