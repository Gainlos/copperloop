from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.comparison import archive, plan, readback
from copperloop.receivers.spec import BOARDS
from copperloop.suite.pack import digest

BASE = Path(__file__).resolve().parents[1]
DOC = BASE / "docs/evaluation/v28"
DATA = DOC / "controls"


def examples():
    records = plan.read(DATA / "paired/records.json")
    traces = plan.read(DATA / "steps.json")
    slots = zip(records, traces["slots"], strict=True)
    for row, slot in slots:
        if row["actor"] == "respond" and row["task"] == "receivers-n03":
            events = [
                dict(**deepcopy(traces["steps"][k]), elapsed_ns=ns)
                for k, ns in zip(slot["sequence"], slot["durations_ns"], strict=True)
            ]
            return row, events


def test_script_and_selected_design_fingerprints():
    files = [
        BASE / "participants" / (name + ".py") for name in ("receiver", "selfcheck", "reviewers")
    ]
    actual = sha256(b"".join(sha256(p.read_bytes()).digest() for p in files)).hexdigest()
    actors = plan.read(DOC / "actors.json")
    assert readback.SPEC["actors_sha256"] == digest(actors)
    assert {a["version"] for a in actors.values()} == {actual}
    evidence = plan.read(DOC.parent / "v21/controls/evidence.json")
    for mode, pinned in readback.SPEC["selection_sha256"].items():
        assert pinned == {
            t["name"]: digest(t["trace"]) for t in evidence["trials"] if t["policy"] == mode
        }


def test_matched_self_check_study():
    assert main(["experiment", "check-readback", str(DATA)]) == 0
    report = readback.check(DATA)
    assert len(report["sessions"]) == 36
    arms = report["arms"]
    assert arms["typical"]["final"]["checked"] == 84
    assert arms["typical"]["final"]["categories"]["uncovered_failure"] == 30
    assert arms["observe"]["final"]["categories"]["detected"] == 30
    respond = arms["respond"]
    assert respond["initial"]["warnings"] == respond["recovered"] == respond["revised"] == 3
    assert respond["final"]["categories"] == {"confirmed": 3444}
    for s in report["sessions"]:
        if s["revised"]:
            assert s["task"] == "receivers-n03"
            a, b = s["checks"]
            assert a["checked_file"] != b["checked_file"]
            assert a["comparison_trial"] != b["comparison_trial"] == s["trial_id"]


@pytest.mark.parametrize(
    "change",
    [
        "scope",
        "stale",
        "wrong-sign",
        "fake",
        "omission",
        "reorder",
        "no-recheck",
        "duration",
        "verdict",
        "choice",
    ],
)
def test_tampered_readback_is_not_coverage(change):
    row, steps = examples()
    own = steps[3]["result"]
    if change == "scope":
        own["mode"] = "typical"
    elif change == "stale":
        steps[3] = steps[1]
    elif change == "wrong-sign":
        own["order"].reverse()
    elif change == "fake":
        own["readings"][0][-1] += 0.001
    elif change == "omission":
        own["readings"].pop()
    elif change == "reorder":
        own["readings"].reverse()
    elif change == "duration":
        steps[3]["elapsed_ns"] = 121_000_000_000
    elif change == "no-recheck":
        del steps[2:]
    elif change == "verdict":
        own["failed"] += 1
    elif change == "choice":
        steps[0]["result"]["eligible"] += 1
    with pytest.raises(ValueError):
        samples = readback.stages(row, steps)
        readback.compare(BOARDS["N03"], samples[-1], row)


def test_provisional_trace_cannot_substitute_for_an_unrun_or_different_slot():
    paired = archive.check(DATA / "paired")
    records = plan.read(DATA / "paired/records.json")
    raw = plan.read(DATA / "steps.json")
    raw["slots"][1] = raw["slots"][0]
    with pytest.raises(ValueError, match="another trial"):
        readback.summarize(paired, records, raw)
    schedule = plan.read(DATA / "paired/plan.json")
    absent = [
        {**{k: r[k] for k in ("actor", "repeat", "task")}, "status": "missing"} for r in records
    ]
    empty = archive.summarize(schedule, absent)
    report = readback.summarize(empty, absent, dict(steps={}, slots=[None] * len(absent)))
    assert all(
        t["unmeasured"] == 12 and not t["final"]["assessed"] for t in report["arms"].values()
    )
    with pytest.raises(ValueError, match="ungraded slot"):
        readback.summarize(empty, absent, raw)
