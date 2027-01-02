"""Counterfactuals, receipt scope, withdrawal and the no-leak condition."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.amendments import archive, gate, participant, study
from copperloop.amendments import events as e
from copperloop.revision import core

P = Path(__file__).resolve().parents[1] / "docs/evaluation/v67"


@pytest.fixture(scope="module")
def data():
    return core._read_record(P / "measurements.json")


def test_results():
    report = archive.load(P)
    t = report["totals"]
    assert (
        t["complete"]
        and t["prefix_checks"] == 24
        and t["assemblies"] == 2
        and t["packages"] == 3
        and t["decisions"] == 60
    )
    base, r, s = [t["arms"][k]["primary"] for k in e.ARMS]
    assert (base["eligible"], base["correct"], base["stale_match"]) == (4, 10, 6)
    assert (
        base["offered"],
        base["illegal_draft"],
        base["accepted_delivery"],
        base["revoked_drafts"],
    ) == (12, 4, 4, 2)
    assert (r["eligible"], r["queries"], r["user"], r["avoidable"], r["avoidable_user"]) == (
        16,
        48,
        16,
        32,
        12,
    )
    assert (s["eligible"], s["queries"], s["user"], s["avoidable"], s["avoidable_user"]) == (
        16,
        16,
        4,
        0,
        0,
    )
    for row in (base, r, s):
        assert (
            row["initial_queries"] == 32
            and row["initial_user"] == 8
            and row["source_refreshes"] == 12
            and row["new_dependencies"] == 4
        )
        assert row["incorrect_acceptances"] == 0
    assert report["rows"]["reuse"]["P8b"]["gate"] == "stale"
    assert report["rows"]["selective"]["P8b"]["after"] == "review"
    for k in ("reload", "selective"):
        rows = report["rows"][k]
        assert all(
            rows["X" + str(i)]["after"] == "withdraw" and rows["X" + str(i)]["reads"][1] == []
            for i in (1, 2)
        )
        assert all(
            rows["X" + str(i)]["after"] == "split" and "permit" in rows["X" + str(i)]["reads"][1]
            for i in (3, 4)
        )


@pytest.mark.parametrize("scenario", e.roster())
@pytest.mark.parametrize("arm", e.ARMS)
def test_isolated_transcript(scenario, arm, data):
    event = e.roster()[scenario]
    row = data["decisions"][scenario + "-" + arm]
    svc = archive.trace(event, arm, data["setup"]["parts"], row)
    assert len(svc.reads[0]) == 2 and len(svc.reads[1]) <= 3
    assert len(set(sum(svc.selections, []))) == sum(map(len, svc.selections))
    if arm == "selective":
        current = event["final"]["required"]
        old = {k for k in svc.reads[0] if event["notice"]["versions"][k] == 1}
        assert set(svc.reads[1]) == set(current) - old
        assert row["submission"]["versions"].keys() == set(current)


def test_refresh_before_seeing_changed_facts(data):
    d = deepcopy(data["decisions"])
    assert archive.verify_pairs(d) == 24
    d["P5a-selective"]["queries"][0]["size"] += 1
    with pytest.raises(ValueError, match="observation_leak"):
        archive.verify_pairs(d)


@pytest.mark.parametrize("bad", ["twice", "budget", "withdrawn", "args", "select", "early"])
def test_service_shape_and_lifecycle(data, bad):
    svc = e.Service(e.roster()["X1"], "selective", data["setup"]["parts"])
    if bad == "early":
        with pytest.raises(ValueError):
            svc.query("scope", {})
        return
    svc.query("brief", {})
    svc.query("scope", {})
    svc.query("station", {})
    svc.query("select_parts", {"target": "eco"})
    with pytest.raises(ValueError):
        if bad == "twice":
            svc.query("scope", {})
        elif bad == "budget":
            svc.query("permit", {})
        elif bad == "args":
            svc.query("next_revision", {"draft": {}, "debug": 1})
        elif bad == "select":
            svc.query("select_parts", {"target": "eco"})
        else:
            svc.query("next_revision", {"draft": {}})
            svc.query("station", {})


def test_receipt_counter_is_not_proof(data):
    parts = data["setup"]["parts"]
    ev = e.roster()["P8b"]
    svc = e.Service(ev, "selective", parts)
    draft = participant.solve(svc.query)
    assert gate.check(draft, ev["notice"], svc.receipts, parts) == "supported"
    assert gate.check(draft, ev["notice"], svc.receipts, {}) == "no_conflict_proof"
    assert gate.check(draft, ev["notice"], {}, parts) == "no_receipt"
    assert gate.check(svc.initial, ev["notice"], svc.receipts, parts) == "stale"
    assert gate.check(svc.initial, e.roster()["X2"]["notice"], svc.receipts, parts) == "withdrawn"
    altered = deepcopy(draft)
    altered["proposal"] = svc.initial["proposal"]
    assert gate.check(altered, ev["notice"], svc.receipts, parts) == "wrong_action"
    altered["versions"].pop("permit")
    assert gate.check(altered, ev["notice"], svc.receipts, parts) == "missing"
    altered["versions"]["permit"] = True
    with pytest.raises(ValueError):
        gate.check(altered, ev["notice"], svc.receipts, parts)


def test_false_clock_claim_and_altered_design(data):
    ev = e.roster()["P3b"]
    svc = e.Service(ev, "selective", data["setup"]["parts"])
    draft = participant.solve(svc.query)
    assert gate.check(draft, ev["notice"], svc.receipts, {}) == "missing_design"
    svc.receipts[("station", 2)]["revision"] = 1
    assert gate.check(draft, ev["notice"], svc.receipts, data["setup"]["parts"]) == "no_receipt"


@pytest.mark.parametrize(
    "attack",
    ["revision", "clock", "missing", "return", "frame", "swap", "capture", "raw", "history"],
)
def test_false_receipts(attack, data):
    row = deepcopy(data["decisions"]["P1b-selective"])
    if attack == "revision":
        row["submission"]["versions"]["scope"] = 1
    elif attack == "clock":
        row["trace"]["received"][0] += 1
    elif attack == "missing":
        row["queries"].pop()
    elif attack == "return":
        row["trace"]["returned"] = 0
    elif attack == "frame":
        row["packets"][1] = 5
    elif attack == "swap":
        row = data["decisions"]["P1a-selective"]
    elif attack == "capture":
        row["environment"]["package"] = True
    elif attack == "history":
        next(r for r in row["queries"] if r["name"] == "next_revision")["args"]["draft"][
            "versions"
        ]["scope"] = 2
    else:
        row["secret"] = "debug"
    with pytest.raises(ValueError):
        archive.trace(e.roster()["P1b"], "selective", data["setup"]["parts"], row)


def test_distinct_records(data):
    other = deepcopy(data)
    del other["decisions"]["P8a-reuse"]
    with pytest.raises(ValueError, match="revision_repeat"):
        archive.compare(P, data, other)


def test_runtime_error_separate():
    row = archive.score("", {}, "", {"trace": {}, "issue": "timeout"}, {}, {}, {})
    t = archive.aggregate({"x": row})
    assert t["runtime_errors"] == 1 and t["offered"] == t["correct"] == 0


def test_locked_guest():
    assert set(study.bundle()) == {"dispatch.py", "participant.py", "guest.py", "__init__.py"}
