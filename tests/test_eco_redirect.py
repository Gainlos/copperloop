"""A side change can use the last submission without borrowing a fifth one."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import arguments
from copperloop.eco.paired import redirect, stress
from copperloop.eco.paired.cross import MIDPOINTS
from copperloop.eco.paired.protocols import FIXTURE_SIZES, REDIRECT, registry
from copperloop.eco.paired.report import audit_trial, audit_view
from copperloop.eco.report import render

DOC = Path(__file__).resolve().parents[1] / "docs/eco/redirect"


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def trace(row):
    return [(t["proposal"], r) for t, r in zip(row["attempts"], row["replies"], strict=True)]


def test_turn_requires_a_failed_fallback_and_one_remaining_submission():
    case = saved("../sizes/summary")["cases"]["E14-48"]
    row = case["rows"][7]
    view = case["view"]
    batch = row["probes"][0]
    history = trace(row)[:3]
    move = redirect.turn(view, batch, history)
    assert move["a"] == move["b"] == [0, -4]
    assert not redirect.turn(view, batch, history[:2])
    for changes in (
        {"remaining": 0},
        {"remaining": 2},
        {"stage": "routing"},
        {"problems": {"overlaps": [["R1", "U1"]]}},
        {"problems": {"overlaps": [["R1", "U1"], ["R6", "D2"]]}},
        {"problems": {"overlaps": [["R1", "R6"]]}},
    ):
        h = deepcopy(history)
        h[-1][1].update(changes)
        assert not redirect.turn(view, batch, h)
    h = deepcopy(history)
    h[-1][0]["order"].reverse()
    assert not redirect.turn(view, batch, h)
    # Reject both a probed pair and a fixed conflict on just one side.
    for other in (move["b"], [2, 3]):
        b = deepcopy(batch)
        b["sites"][0] = {"a": move["a"], "b": other}
        b["reply"]["placement_problems"][0] = {"overlaps": [["R1", "U1"]]}
        assert not redirect.turn(view, b, history)


def test_previous_five_board_histories_never_take_the_new_branch():
    panel = saved("../persistence/summary")["cases"]
    assert len(panel) == 5
    for case in panel.values():
        for row in case["rows"][1::2]:
            h = trace(row)
            for i in range(len(h) + 1):
                assert redirect.turn(case["view"], row["probes"][0], h[:i]) is None


def test_registered_cross_separates_known_and_unmeasured_conditions():
    plan, checks = saved("plan"), saved("calibration")
    orders = registry(REDIRECT)
    assert plan["design"] == stress.design(list(orders), REDIRECT)
    assert list(orders) == plan["known"] + plan["new"]
    assert plan["known"] == list(registry(FIXTURE_SIZES))
    assert plan["new"] == list(MIDPOINTS)
    assert set(orders) == set(checks)
    assert {k: v for k, v in checks.items() if k in plan["known"]} == saved("../sizes/calibration")
    witness = saved("../thermo/calibration")["proposal"]
    for key, order in orders.items():
        assert checks[key]["proposal"] == witness and checks[key]["grade"]["passed"]
        assert (0.6 in [round(right - left, 1) for left, _, right, _ in order.slots]) == (
            key in MIDPOINTS
        )
        assert arguments(["eco", "redirect", "--case", key]).cases == [key]
    with pytest.raises(SystemExit):
        arguments(["eco", "sizes", "--case", plan["new"][0]])


def test_all_control_prefixes_and_last_submission_geometry(tmp_path):
    plan, data, stats = saved("plan"), saved("summary"), saved("statistics")
    assert data["protocol"] == plan["protocol"] == REDIRECT
    assert data["design"] == plan["design"]
    prior = saved("../sizes/summary")["cases"]
    checks = saved("calibration")
    for k, case in data["cases"].items():
        view = case["view"]
        order = registry(REDIRECT)[k]
        audit_view(view, order)
        audit_trial(checks[k], view, order)
        assert len(case["rows"]) == 38
        if k in prior:
            assert view == prior[k]["view"]
            assert case["rows"][::2] == prior[k]["rows"][1::2]
    groups = stats["groups"]
    assert len(groups) == 152
    for g in groups:
        case = data["cases"][g["case"]]
        j = 2 * (g["index"] - 1)
        a, b = case["rows"][j : j + 2]
        assert a["probes"] == b["probes"] and len(a["probes"]) == 1
        assert len(a["probes"][0]["sites"]) == 6
        assert a["attempts"][:3] == b["attempts"][:3]
        assert a["replies"][:3] == b["replies"][:3]
        assert all(1 <= len(r["attempts"]) <= 4 for r in (a, b))
        if not g["turn"]:
            assert a["attempts"] == b["attempts"]
            continue
        assert g["turn"]["submission"] == g["diverged_at"] == 4
        failed, final = [t["proposal"] for t in b["attempts"][2:]]
        assert failed["a"] == failed["b"] == g["turn"]["previous"]
        assert final["a"] == final["b"] == g["turn"]["offset"]
        x, y = failed["a"]
        assert final["a"] in ([-y, x], [y, -x])
        assert g["turn"]["hits"] == b["replies"][2]["problems"]["overlaps"]
    for cohort in ("known", "new"):
        subset = [g for g in groups if g["case"] in plan[cohort]]
        assert len(subset) == 76
        assert stats["cohorts"][cohort] == stress.summarize(subset, plan["design"]["arms"])
    assert stats["totals"] == stress.summarize(groups, plan["design"]["arms"])
    assert stats["cohorts"]["known"]["gained"] == 13
    case = data["cases"]["E14-48"]
    assert stress.pair_stats("E14-48", 4, case["view"], case["rows"][6:8]) in groups
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    html = (tmp_path / "index.html").read_text()
    assert "V0.7.25" in html and "showSizes();" in html and "group.turn" in html
