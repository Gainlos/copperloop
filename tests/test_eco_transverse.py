"""The fourth move can use public geometry but never a new placement probe."""

import json
from copy import deepcopy
from pathlib import Path

from copperloop.eco.paired import clearance, stress
from copperloop.eco.paired.protocols import ASPECT, TRANSVERSE, registry
from copperloop.eco.report import render

DOC = Path(__file__).resolve().parents[1] / "docs/eco/transverse"


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def trace(row):
    return [(t["proposal"], r) for t, r in zip(row["attempts"], row["replies"], strict=True)]


def test_copper_only_trigger_is_last_and_requires_the_rejected_translation():
    case = saved("../aspect/summary")["cases"]["E14-48-BX"]
    view = case["view"]
    row = case["rows"][7]
    batch = row["probes"][0]
    history = trace(row)[:3]
    move = clearance.change(view, batch, history)
    assert move["a"] == move["b"] == [0, -4]
    assert not clearance.change(view, batch, history[:2])
    for changes in (
        {"remaining": 0},
        {"remaining": 2},
        {"stage": "routing"},
        {"problems": {}},
        {"problems": {"pad_clearance": []}},
        {"problems": {"pad_clearance": [["R1", "pad", "GND"]]}},
        {"problems": dict(history[-1][1]["problems"], overlaps=[["R1", "U1"]])},
    ):
        h = deepcopy(history)
        h[-1][1].update(changes)
        assert not clearance.change(view, batch, h)
    h = deepcopy(history)
    h[-1][0]["order"].reverse()
    assert not clearance.change(view, batch, h)
    # With a known obstacle at the preferred position the search must not reuse it.
    prior = deepcopy(batch)
    prior["sites"][0] = {"a": [0, -4], "b": [4, -8]}
    prior["reply"]["placement_problems"][0] = {"overlaps": [["R1", "U1"]]}
    alternative = clearance.change(view, prior, history)
    assert alternative and alternative["a"] == alternative["b"] == [0, -5]


def test_preceding_panels_keep_every_decision():
    for name in ("persistence", "redirect"):
        for case in saved("../" + name + "/summary")["cases"].values():
            for row in case["rows"][1::2]:
                h = trace(row)
                for i in range(len(h) + 1):
                    assert clearance.change(case["view"], row["probes"][0], h[:i]) is None


def test_registered_comparison_keeps_three_submissions_and_every_control(tmp_path):
    data, plan, stats = saved("summary"), saved("plan"), saved("statistics")
    prior = saved("../aspect/summary")
    assert registry(ASPECT) == registry(TRANSVERSE)
    assert data["protocol"] == plan["protocol"] == TRANSVERSE
    assert data["design"] == plan["design"] == stress.design(list(registry(TRANSVERSE)), TRANSVERSE)
    assert data["design"]["clearance"]
    for k, v in prior["design"].items():
        if k != "arms":
            assert data["design"][k] == v
    for key, case in data["cases"].items():
        assert case["view"] == prior["cases"][key]["view"]
        assert case["rows"][::2] == prior["cases"][key]["rows"][1::2]
    assert len(stats["groups"]) == 76
    for g in stats["groups"]:
        c = data["cases"][g["case"]]
        start = 2 * (g["index"] - 1)
        a, b = c["rows"][start : start + 2]
        assert a["probes"] == b["probes"] and len(a["probes"]) == 1
        assert len(b["probes"][0]["sites"]) == 6 and len(b["attempts"]) <= 4
        assert a["attempts"][:3] == b["attempts"][:3]
        assert a["replies"][:3] == b["replies"][:3]
        if g["axis_change"]:
            assert g["case"] == "E14-48-BX" and g["turn"] is None
            assert g["axis_change"]["submission"] == g["diverged_at"] == 4
            assert g["axis_change"]["previous"] == b["attempts"][2]["proposal"]["a"]
            assert g["axis_change"]["conflicts"] == b["replies"][2]["problems"]["pad_clearance"]
            assert g["axis_change"]["offset"] == b["attempts"][3]["proposal"]["a"]
        else:
            assert a["attempts"] == b["attempts"]
    assert stats["totals"] == stress.summarize(stats["groups"], data["design"]["arms"])
    assert stats["totals"]["gained"] == 18 and stats["totals"]["lost"] == 0
    assert (
        stats["totals"]["redirect"]["attempts"] == stats["totals"]["transverse"]["attempts"] == 251
    )
    c = data["cases"]["E14-48-BX"]
    assert stress.pair_stats("E14-48-BX", 4, c["view"], c["rows"][6:8]) in stats["groups"]
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    page = (tmp_path / "index.html").read_text()
    assert "V0.7.27" in page and "新增换轴" in page
