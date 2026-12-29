import json
from pathlib import Path

import pytest

from copperloop.eco.paired import refine, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(edition="refine"):
    return json.loads((DOC / edition / "summary.json").read_bytes())


def test_refinement_keeps_the_v0710_control_and_recomputes_metrics():
    data = archive()
    old = archive("restart")
    for k, c in data["cases"].items():
        assert old["cases"][k]["rows"][1::2] == c["rows"][::2]
    stats = stress.audit(data)
    assert stats == json.loads((DOC / "refine/statistics.json").read_bytes())
    assert stats["totals"]["changed"] == 0
    assert stats["boards"]["E10"]["lost"] == 1
    assert stats["boards"]["E10"]["gained"] == 7


def test_only_a_skew_miss_qualifies_and_best_survives_a_collision():
    def reply(skew, failed):
        return dict(stage="grade", skew_mm=skew, failed=failed, remaining=1)

    invalid = [({}, reply(0.5, [])), ({}, reply(0.7, ["skew", "drc"]))]
    assert refine.incumbent(invalid) is None
    preferred = ({}, reply(1.2, ["skew"]))
    history = [
        *invalid,
        preferred,
        ({}, reply(1.4, ["skew"])),
        ({}, dict(stage="placement", remaining=0)),
    ]
    assert refine.incumbent(history) == preferred
    assert refine.refinement({}, {}, history) is None


def test_return_to_a_routable_pair_and_hold_longer_channel_and_order():
    case = archive()["cases"]["E10"]
    row = case["rows"][13]
    history = [(t["proposal"], r) for t, r in zip(row["attempts"], row["replies"], strict=True)]
    assert history[0][1]["stage"] == "grade" and history[1][1]["stage"] == "placement"
    p = refine.refinement(case["view"], row["probes"][0], history[:2])
    assert p == history[2][0]
    best = history[0][0]
    assert p["order"] == best["order"] and p["b"] == best["b"] and p["a"] != best["a"]
    assert history[2][1]["passed"] and history[2][1]["skew_mm"] < 1


def test_fixed_data_and_revisions_are_audited():
    data = archive()
    case = data["cases"]["E10"]
    group = case["rows"][7]
    plan = group["probes"][0]["search"]
    group["attempts"][-1]["proposal"]["b"][1] += 1
    with pytest.raises(ValueError, match="policy decision"):
        stress.validate(group, case["view"], plan, "refine")
    data["design"]["refine"] = "changed"
    with pytest.raises(ValueError, match="design"):
        stress.audit(data)
