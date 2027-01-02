from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.bench import archive, experiment, review
from copperloop.blind.workorder import parse

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v60"


@pytest.fixture(scope="module")
def data():
    return parse((ROOT / "measurements.json").read_bytes())


def test_same_draft_trial():
    report = archive.load(ROOT)
    summary = report["totals"]
    assert summary["calibrated"] and not summary["withheld"]
    assert summary["native_per_batch"] == [18, 18] and summary["decisions_per_batch"] == 40
    assert not any(
        summary[k]
        for k in (
            "approvals",
            "model_calls",
            "holdouts",
            "fresh_native",
            "runtime_errors",
            "budget_exhausted",
            "unresolved",
        )
    )
    keep, nominal, complete, rebuild = [
        summary["arms"][k] for k in ("keep", "nominal", "complete", "rebuild")
    ]
    for v, n in zip((keep, nominal, complete, rebuild), (3, 5, 9, 9), strict=True):
        assert v["passed"] == n and v["initial_pass"] == 3 and v["initial_fail"] == 6
        assert v["attempts"] == v["confirmed"] == 9 and v["regression"] == 0
        assert v["repaired"] == n - 3
    assert nominal["predicted_pass_rejected"] == 4
    assert complete["changed_clean"] == 0 and rebuild["changed_clean"] == 1
    assert complete["effort"]["search"] < rebuild["effort"]["search"] / 3
    assert complete["conflict"] == ["referred"]
    assert report["rows"]["T06/complete"]["changed"] == ["positions"]
    assert report["rows"]["T08/complete"]["changed"] == ["thresholds"]


@pytest.mark.parametrize(
    "action", ["size", "history", "scope", "drop", "guest", "submit", "cleanup", "edit", "work"]
)
def test_replay_every_receipt(data, action):
    key = "T06/complete"
    d = deepcopy(data["decisions"][key])
    if action == "size":
        d["trace"]["received"][4] -= 1
    elif action == "history":
        d["history"][0]["ok"] = False
    elif action == "scope":
        d["queries"][1]["args"]["scope"] = "nominal"
    elif action == "drop":
        d["queries"].pop()
    elif action == "guest":
        d["environment"]["package"] = True
    elif action == "submit":
        d["submission"]["final"]["approved"] = True
    elif action == "cleanup":
        d["trace"]["closed"] = False
    elif action == "edit":
        d["submission"]["final"]["proposal"]["positions"]["B"] = 3
    else:
        d["submission"]["work"] = 0
    with pytest.raises(ValueError):
        review.replay(key, d)


def test_drift_preserved(data, monkeypatch):
    stats = parse((ROOT / "summary.json").read_bytes())["rows"]
    monkeypatch.setattr(review, "inspect", lambda folder, data: stats)
    altered = deepcopy(data)
    key = "T06/complete"
    receipt = altered["links"][key]["B"]
    altered["grades"][receipt]["status"] = "unresolved"
    changed = archive.compare(ROOT, data, altered)
    assert not changed["totals"]["calibrated"] and key in changed["totals"]["withheld"]
    assert changed["rows"][key]["status"] == "disputed"
    assert changed["totals"]["arms"]["complete"]["attempts"] == 9


def test_every_link_includes_profile(data):
    mapping, jobs = experiment.queue(data["decisions"])
    assert len(jobs) == 18 and mapping == data["links"]
    assert mapping["T01"]["A"] != mapping["T02"]["A"]
    assert mapping["T06"]["A"] == mapping["T06/complete"]["A"]
    assert mapping["T06"]["B"] != mapping["T06/complete"]["B"]
    assert not mapping["T10/complete"]
