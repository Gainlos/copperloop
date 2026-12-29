import json
from pathlib import Path

import pytest

from copperloop.eco.paired import refine, safeguard, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name="safeguard"):
    return json.loads((DOC / name / "summary.json").read_bytes())


def test_known_conditions_rerun_and_holdout_scored_separately():
    old = archive("refine")
    now = archive()
    for k, c in now["cases"].items():
        assert c["rows"][:22:2] == old["cases"][k]["rows"][1::2]
        assert len(c["rows"]) == 38
        axial = [r["probes"][0]["search"] for r in c["rows"][22::2]]
        assert {(x["part"], tuple(x["center"])) for x in axial} == {
            (part, p) for part in "ab" for p in safeguard.AXES
        }
        for p in axial:
            assert len({tuple(q[p["part"]]) for q in p["choices"]}) == 6
    stats = stress.audit(now)
    assert stats == json.loads((DOC / "safeguard/statistics.json").read_bytes())
    assert [s["n"] for s in stats["splits"].values()] == [9, 24, 24]
    assert stats["totals"]["changed"] == 0
    assert stats["splits"]["original"]["gained"] == 1


def test_checked_escape_from_original_regression():
    case = archive()["cases"]["E10"]
    a, b = case["rows"][:2]
    assert not a["replies"][-1]["passed"] and b["replies"][-1]["passed"]
    view = case["view"]
    batch = b["probes"][0]
    history = []
    different = False
    for t, r in zip(b["attempts"], b["replies"], strict=True):
        revision = refine.refinement(view, batch, history)
        if revision and revision != t["proposal"]:
            different = True
            anchor, _ = refine.incumbent(history)
            for p in [anchor, t["proposal"]]:
                k = batch["sites"].index(dict(a=p["a"], b=p["b"]))
                assert not batch["reply"]["placement_problems"][k]
        history.append((t["proposal"], r))
    assert different


def test_guard_keeps_an_unprobed_incumbent(monkeypatch):
    def fail(*a):
        pytest.fail("must not return to an unrelated probe region")

    monkeypatch.setattr(safeguard.search, "next_hint", fail)
    case = archive()["cases"]["E10"]
    row = case["rows"][7]
    history = [
        (t["proposal"], r) for t, r in zip(row["attempts"][:2], row["replies"][:2], strict=True)
    ]
    view = case["view"]
    batch = row["probes"][0]
    p = refine.refinement(view, batch, history)
    assert p and safeguard.checked_revision(view, batch, history, p) == p


def test_no_cherry_picking_probe_centres():
    data = archive()
    data["design"]["axial_centres"].pop()
    with pytest.raises(ValueError, match="design"):
        stress.audit(data)
