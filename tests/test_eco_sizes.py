"""Paired robustness to changes in fixture size on a single, known PCB."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest

from copperloop.cli import arguments
from copperloop.eco.paired import search, stress
from copperloop.eco.paired.protocols import FIXTURE_SIZES, PERSISTENCE, registry
from copperloop.eco.paired.report import audit_trial, audit_view
from copperloop.eco.paired.thermo import THERMO
from copperloop.eco.report import render

DOC = Path(__file__).resolve().parents[1] / "docs/eco/sizes"


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def test_factorial_geometry_budget_and_separate_calibration():
    plan, data = saved("plan"), saved("summary")
    checks = saved("calibration")
    orders = registry(FIXTURE_SIZES)
    assert data["protocol"] == plan["protocol"] == FIXTURE_SIZES
    assert data["design"] == plan["design"] == stress.design(list(orders), FIXTURE_SIZES)
    assert set(orders) == checks.keys() == data["cases"].keys()
    assert set(orders).isdisjoint(registry(PERSISTENCE))
    prior = saved("../persistence/plan")["design"]
    assert {k: v for k, v in prior.items() if k != "cases"} == {
        k: v for k, v in plan["design"].items() if k not in ("cases", "sizes")
    }
    witness = saved("../thermo/calibration")["proposal"]
    for (k, order), (a, b) in zip(orders.items(), product((0.4, 0.8), repeat=2), strict=True):
        case = data["cases"][k]
        assert replace(order, id=THERMO.id, slots=THERMO.slots) == THERMO
        for slot, body, d in zip(order.slots, case["view"]["bodies"], (a, b), strict=True):
            assert slot[2:] == pytest.approx(body[2:])
            assert (slot[2] - slot[0], slot[3] - slot[1]) == pytest.approx((d, d))
        audit_view(case["view"], order)
        audit_trial(checks[k], case["view"], order)
        assert checks[k]["proposal"] == witness and checks[k]["grade"]["passed"]
        assert arguments(["eco", "sizes", "--case", k]).cases == [k]
    with pytest.raises(SystemExit):
        arguments(["eco", "sizes", "--case", "E14"])


def test_asymmetric_losses_are_retained_and_explained(tmp_path):
    data, stats = saved("summary"), saved("statistics")
    assert len(stats["groups"]) == 76
    assert stats["totals"] == stress.summarize(stats["groups"], data["design"]["arms"])
    assert [b["persistence"]["passed"] for b in stats["boards"].values()] == [19, 6, 19, 19]
    for group in stats["groups"]:
        case = data["cases"][group["case"]]
        idx = 2 * (group["index"] - 1)
        a, b = case["rows"][idx : idx + 2]
        assert a["probes"] == b["probes"] and len(a["probes"]) == 1
        assert len(a["probes"][0]["sites"]) == 6 and max(len(r["attempts"]) for r in (a, b)) <= 4
        if group["persistence"]["passed"]:
            continue
        assert group["case"] == "E14-48" and not group["bilateral"]["passed"]
        assert group["escapes"][0]["offset"] == [-4, 0]
        assert b["replies"][2]["problems"]["overlaps"] == [["R6", "D2"]]
        assert b["replies"][3]["problems"] == b["replies"][0]["problems"]
    case = data["cases"]["E14-48"]
    for i, excluded in [(1, True), (4, False)]:
        batch = case["rows"][i * 2 - 1]["probes"][0]
        blocked, _ = search.placement_memory(case["view"], batch, [])
        assert any(p == (-4, 0) for _, p in blocked) == excluded
        assert not any(p == (0, -4) for _, p in blocked)
        assert (
            stress.pair_stats("E14-48", i, case["view"], case["rows"][i * 2 - 2 : i * 2])
            in stats["groups"]
        )
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    page = (tmp_path / "index.html").read_text()
    assert "V0.7.24" in page and "showSizes();" in page and "data-size" in page
