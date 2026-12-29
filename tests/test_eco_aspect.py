"""Single-boundary changes, with independent controls for geometry and decisions."""

import json
from pathlib import Path

from copperloop.eco.paired import stress
from copperloop.eco.paired.aspect import ASPECTS, BASE
from copperloop.eco.paired.protocols import ASPECT, REDIRECT, registry
from copperloop.eco.paired.report import audit_trial, audit_view
from copperloop.eco.paired.search import options
from copperloop.eco.report import render

DOC = Path(__file__).resolve().parents[1] / "docs/eco/aspect"


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def test_frozen_rectangles_change_just_one_extent_at_a_time():
    data, plan, checks = saved("summary"), saved("plan"), saved("calibration")
    assert data["protocol"] == plan["protocol"] == ASPECT
    assert data["design"] == plan["design"] == stress.design(list(ASPECTS), ASPECT)
    assert not set(ASPECTS).intersection(registry(REDIRECT))
    assert set(ASPECTS) == set(data["cases"]) == set(checks)
    original = saved("../redirect/plan")["design"]
    assert {k: v for k, v in data["design"].items() if k not in ("cases", "aspect")} == {
        k: v for k, v in original.items() if k != "cases"
    }
    witness = saved("../thermo/calibration")["proposal"]
    changed = set()
    for key, order in ASPECTS.items():
        (delta,) = [
            (i, j)
            for i, (a, b) in enumerate(zip(BASE.slots, order.slots, strict=True))
            for j, (x, y) in enumerate(zip(a, b, strict=True))
            if x != y
        ]
        changed.add(delta)
        view = data["cases"][key]["view"]
        audit_view(view, order)
        audit_trial(checks[key], view, order)
        assert checks[key]["proposal"] == witness and checks[key]["grade"]["passed"]
    assert changed == {(0, 0), (0, 1), (1, 0), (1, 1)}


def test_redirect_distinguishes_transferred_overlap_from_copper_only(tmp_path):
    data, stats = saved("summary"), saved("statistics")
    assert len(stats["groups"]) == 76
    assert stats["totals"] == stress.summarize(stats["groups"], data["design"]["arms"])
    bx = data["cases"]["E14-48-BX"]
    choices = {o.offset for o in options(bx["view"], 1)}
    assert (-3, 0) in choices and (0, -3) not in choices and (0, -4) in choices
    for g in stats["groups"]:
        c = data["cases"][g["case"]]
        start = 2 * (g["index"] - 1)
        a, b = c["rows"][start : start + 2]
        assert a["probes"] == b["probes"] and len(a["probes"]) == 1
        assert len(b["probes"][0]["sites"]) == 6
        assert a["attempts"][:3] == b["attempts"][:3]
        assert all(1 <= len(r["attempts"]) <= 4 for r in (a, b))
        if g["turn"]:
            assert g["case"] == "E14-48-AY" and g["turn"]["hits"] == [["R6", "D2"]]
            assert g["turn"]["offset"] == [0, -4] and b["replies"][-1]["passed"]
        else:
            assert a["attempts"] == b["attempts"]
        if not b["replies"][-1]["passed"]:
            assert c is bx and len(b["attempts"]) == 4
            assert set(b["replies"][2]["problems"]) == {"pad_clearance"}
            assert b["replies"][2]["problems"]["pad_clearance"] == [
                ["R1", "via", "/GND"],
                ["R1", "track", "/GND"],
            ]
    assert stats["totals"]["gained"] == 13 and stats["totals"]["neither"] == 18
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    html = (tmp_path / "index.html").read_text()
    assert "V0.7.26" in html and "单轴平移" in html
