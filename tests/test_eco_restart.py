import json
from pathlib import Path

import pytest

from copperloop.eco.paired import restart, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(edition="restart"):
    return json.loads((DOC / edition / "summary.json").read_bytes())


def test_match_every_v079_baseline_and_score_changed_paths():
    old = archive("margin")
    new = archive()
    for k, c in new["cases"].items():
        assert c["view"] == old["cases"][k]["view"]
        assert c["rows"][::2] == old["cases"][k]["rows"][1::2]
    stats = stress.audit(new)
    assert stats == json.loads((DOC / "restart/statistics.json").read_bytes())
    assert stats["totals"]["changed"] == 0
    assert stats["totals"]["gained"] == 7 and stats["totals"]["lost"] == 0
    assert stats["totals"]["diverged"] == 20
    assert stats["splits"]["original"]["diverged"] == 0


def test_trigger_only_after_failures():
    def failure(stage, **kw):
        return ({}, dict(stage=stage, remaining=2, **kw))

    block = failure("routing", blocking_indices=[1])
    assert restart.trigger([]) is None
    assert restart.trigger([block]) is None
    assert restart.trigger([block, block]) == "repeated"
    assert restart.trigger([failure("routing", blocking_indices=[])]) == "unblocked"
    assert restart.trigger([failure("placement")]) == "placement"
    assert restart.trigger([block, failure("grade")]) is None
    assert restart.trigger([({}, dict(remaining=0, stage="placement"))]) is None


def test_skips_known_conflicts_and_falls_back_if_no_global_option(monkeypatch):
    case = archive()["cases"]["E11"]
    row = case["rows"][7]
    batch = row["probes"][0]
    first = row["attempts"][0]["proposal"]
    history = [(first, row["replies"][0])]
    assert restart.alternative(case["view"], batch, history) == row["attempts"][1]["proposal"]
    monkeypatch.setattr(restart, "shortlist", lambda *_: dict(choices=[first]))
    assert restart.alternative(case["view"], batch, history) is None


@pytest.mark.parametrize("field", ["arm", "caphash", "probes", "repeat", "actions"])
def test_cannot_change_restart_inputs(field):
    data = archive()
    case = data["cases"]["E11"]
    data.update(cases={"E11": case}, design=stress.design(["E11"], stress.RESTART))
    row = case["rows"][1]
    if field == "arm":
        row["arm"] = "margin"
    if field == "caphash":
        data["design"]["restart"] = ""
    if field == "probes":
        row["probes"][0]["reply"]["placement_problems"][2]["extra"] = 1
    if field == "repeat":
        row["attempts"] += row["attempts"]
        row["replies"] += row["replies"]
    if field == "actions":
        row["attempts"][0]["proposal"]["order"].reverse()
    with pytest.raises(ValueError):
        stress.audit(data)
