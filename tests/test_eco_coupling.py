import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.eco.paired import coupling, stress

ROOT = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name="coupling"):
    return json.loads((ROOT / name / "summary.json").read_bytes())


def example():
    case = archive()["cases"]["E11"]
    row = case["rows"][25]
    history = [(t["proposal"], r) for t, r in zip(row["attempts"], row["replies"], strict=True)]
    return case["view"], row["probes"][0], history[:3]


def test_joint_selection_and_frozen_controls():
    data = archive()
    assert data["design"] == stress.design(["E10", "E11", "E12"], stress.COUPLING)
    old = archive("recall")
    groups = []
    for k, c in data["cases"].items():
        assert c["view"] == old["cases"][k]["view"]
        assert c["rows"][::2] == old["cases"][k]["rows"][1::2]
        for i, (a, b) in enumerate(zip(c["rows"][::2], c["rows"][1::2], strict=True), 1):
            assert b["arm"] == "coupling"
            assert len(b["probes"]) == 1 and len(b["attempts"]) <= 4
            if a["attempts"] != b["attempts"]:
                stress.validate(b, c["view"], a["probes"][0]["search"], "coupling")
            groups.append(stress.pair_stats(k, i, c["view"], [a, b]))
    stats = json.loads((ROOT / "coupling/statistics.json").read_bytes())
    assert groups == stats["groups"] and len(groups) == 57
    assert stress.summarize(groups, ("recall", "coupling")) == stats["totals"]
    assert [(x["case"], x["index"], x["diverged_at"]) for x in groups if x["responses"]] == [
        ("E11", 13, 4)
    ]
    assert stats["totals"]["coupling"]["passed"] == 57


def test_response_and_safe_interpolation(monkeypatch):
    view, batch, h = example()
    assert coupling.response(h) == dict(
        moved="a", stationary="b", gain_mm=0.470710, drift_mm=0.282843, net_mm=0.187867
    )
    action = coupling.joint(view, batch, h)
    assert action["order"] == h[-1][0]["order"]
    assert action["b"] != h[-1][0]["b"]
    assert action == archive()["cases"]["E11"]["rows"][25]["attempts"][3]["proposal"]
    first = coupling.search.shortlist(view, "neutral")["choices"][0]
    # The public pilot moved beyond all observed clear positions and collided.
    monkeypatch.setattr(coupling.search, "shortlist", lambda *_: dict(choices=[first]))
    assert coupling.joint(view, batch, h) is None


def test_axis_symmetry_and_empty_envelope():
    view, batch, h = example()
    mirrored = deepcopy(h)
    for p, r in mirrored:
        p["b"], p["a"] = p["a"], p["b"]
        if "lengths_mm" in r:
            r["lengths_mm"].reverse()
    assert coupling.response(mirrored)["stationary"] == "a"
    batch["reply"]["placement_problems"] = [dict(overlaps=[["R12", "X"]])] * 6
    assert coupling.joint(view, batch, h) is None


@pytest.mark.parametrize(
    "problem",
    ["priority", "both", "same", "crossed", "stage", "other", "budget", "unchanged", "drift"],
)
def test_incomparable_grades_cannot_trigger(problem):
    _, _, h = example()
    p, r = h[-1]
    if problem == "priority":
        p["order"].reverse()
    elif problem == "both":
        p["b"][0] += 1
    elif problem == "same":
        p["a"] = h[-2][0]["a"]
    elif problem == "crossed":
        r["lengths_mm"].reverse()
    elif problem == "stage":
        r["stage"] = "routing"
    elif problem == "other":
        r["failed"].append("length")
    elif problem == "budget":
        r["remaining"] = 0
    elif problem == "unchanged":
        r["lengths_mm"][0] = h[-2][1]["lengths_mm"][0]
    else:
        r["lengths_mm"][1] = h[-2][1]["lengths_mm"][1]
    assert coupling.response(h) is None
