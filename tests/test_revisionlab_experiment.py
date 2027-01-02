"""The guest receives a single bound observation. The host retains all authority."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.blind.workorder import parse
from copperloop.revision import core
from copperloop.revisionlab import archive, host, study, verification
from copperloop.transferlab import replay

P = Path("docs/evaluation/v52")


@pytest.fixture(scope="module")
def measured():
    return parse((P / "measurements.json").read_bytes())


def test_frozen_measurements_and_denominators():
    report = archive.load(P)
    totals = report["totals"]
    assert totals["attempts"] == 36 and totals["drafts"] == 12 and totals["projects"] == 3
    assert totals["orders"] == 4 and totals["peak_frame"] <= 32768
    assert totals["unique_grades"] == [18, 18]
    assert totals["rejected_controls"] == totals["protocol_controls"] == 9
    assert totals["holdouts"] == totals["approved"] == totals["model_calls"] == 0
    for mode in study.ARMS:
        assert totals["arms"][mode]["attempts"] == 12
    assert totals["arms"]["revise"]["outside_changed"] == 0
    assert totals["arms"]["revise"]["values_changed"] == 0
    assert totals["arms"]["restart"]["clean_changed"] == 4


def test_observation_service_is_one_shot_and_cannot_write():
    calls = []
    api = study.Session(
        "revise",
        [],
        "a" * 64,
        {"status": "partial"},
        SimpleNamespace(ask=lambda n, x: calls.append(n)),
    )
    assert api.ask("draft", {})["snapshot"] == "a" * 64
    assert api.ask("preflight", {"snapshot": "a" * 64}) == {"status": "partial"}
    for name in ("draft", "preflight", "submit", "grade", "approve", "load"):
        with pytest.raises(ValueError, match="read_only"):
            api.ask(name, {})
    for _ in range(24):
        api.ask("brief", {})
    assert len(calls) == 24
    with pytest.raises(ValueError, match="query_budget"):
        api.ask("brief", {})


def test_tool_requires_the_advertised_snapshot():
    api = study.Session("report", [], "a" * 64, {}, None)
    api.ask("draft", {})
    with pytest.raises(ValueError, match="bound_observation"):
        api.ask("preflight", {"snapshot": "b" * 64})
    with pytest.raises(ValueError, match="draft_first"):
        study.Session("report", [], "a" * 64, {}, None).ask("window", {})


@pytest.mark.parametrize(
    "attack",
    ["snapshot", "response", "frame", "output", "values", "scope", "charge", "closed", "pages"],
)
def test_replay_detects_phantom_or_tampered_queries(measured, attack):
    key = "CTL01-cc/open"
    row = deepcopy(measured["decisions"][key + "/revise"])
    scan = measured["scans"][key]
    prior = parse((P.parent / "v51/measurements.json").read_bytes())["decisions"]["CTL01-cc/full"]
    original = study.drafts(P)[key]
    if attack == "snapshot":
        row["queries"][1]["args"]["snapshot"] = "0" * 64
    elif attack == "response":
        row["queries"][1]["response"] = "a" * 64
    elif attack == "frame":
        row["trace"]["sent"][0] = 32769
    elif attack == "output":
        row["trace"]["received"][-1] += 1
    elif attack == "values":
        row["submission"]["channels"][0]["series_k"] += 1
    elif attack == "scope":
        row["submission"]["channels"][1]["sign"] *= -1
    elif attack == "charge":
        row["submission"]["queries"] -= 1
    elif attack == "closed":
        row["trace"]["closed"] = False
    else:
        row["queries"][-1]["args"]["offset"] += 1
    with pytest.raises(ValueError):
        verification.conversation("revise", original, scan, None, row, prior)


def test_contact_alternatives_only_cover_known_digests_on_same_failed_board():
    pair = replay.catalog(P.parent / "v47")["CTL01-cc/open"]
    saved, choices = pair
    assert len(choices) > 1
    assert {verification.diagnose(saved, x, pair) for x in choices} == {min(choices)}
    unexpected = "b" * 64
    assert verification.diagnose(saved, unexpected, pair) == unexpected
    assert verification.diagnose("a" * 64, max(choices), pair) == max(choices)


def test_physical_failure_cannot_be_made_clean_by_observation(measured):
    key = "PWR10-cc/masked"
    scan = deepcopy(measured["scans"][key])
    grade = measured["grades"][measured["links"][key]]
    scan["public"]["checks"]["short"] = "pass"
    with pytest.raises(ValueError, match="reported_observation"):
        verification.audit_scan("PWR10-cc", scan, grade, None)
    scan["issues"] = []
    scan["public"].update(
        checks=dict(open="pass", short="pass", clearance="pass"), affected=[], other=False
    )
    with pytest.raises(ValueError, match="error_inventory"):
        verification.audit_scan("PWR10-cc", scan, grade, None)


@pytest.mark.parametrize("field", ["lead", "saved", "diagnostics", "missing"])
def test_compare_rejects_grade_substitution(measured, field):
    name = "CTL01-cc/open/revise"
    sample = deepcopy(measured)
    record = sample["grades"][sample["links"][name]]
    if field == "lead":
        record["receipt"]["size"]["lead_mm"] += 1
    elif field == "missing":
        del sample["links"][name]
    else:
        record["physical"]["after"][field] = "f" * 64
    if field == "saved":
        # Replaying recorded evidence cannot prove the saved bytes. Changing
        # even this single field must change the paired evidence.
        assert archive.bundle(sample, "CTL01-cc/open", name) != archive.bundle(
            measured, "CTL01-cc/open", name
        )
    else:
        with pytest.raises((ValueError, KeyError)):
            verification.inspect(P, sample)


def test_review_cannot_restore_an_unrelated_task(tmp_path):
    r = core.Review(
        "different",
        "0" * 64,
        {"old": b"1"},
        {"new": b"2"},
        {},
        {"status": "issues"},
        {"status": "clean"},
        {},
    )
    run = tmp_path / "stage"
    approval = core.stage(r, run)["approval_sha256"]
    args = SimpleNamespace(
        action="revert",
        run=run,
        out=tmp_path / "restored",
        archive=P,
        cache=tmp_path / "cache",
        approval=approval,
    )
    with pytest.raises(ValueError, match="wrong_review"):
        host.review_copy(args)
    assert not args.out.exists()


def test_local_copy_approval_is_bound_and_restore_exact(tmp_path, monkeypatch):
    r = core.Review(
        "CTL01-cc",
        verification.POLICY,
        {"old": b"1"},
        {"new": b"2"},
        {},
        {"status": "issues"},
        {"status": "clean"},
        {},
    )
    monkeypatch.setattr(host, "inspection", lambda _: r)
    run = tmp_path / "stage"
    args = SimpleNamespace(
        action="stage",
        out=run,
        archive=P,
        cache=tmp_path / "cache",
        draft=tmp_path / "d",
        candidate=tmp_path / "c",
    )
    receipt = host.review_copy(args)
    assert receipt["status"] == "pending" and not receipt["production_approved"]
    args.run, args.out, args.action, args.approval = run, tmp_path / "copied", "decide", "a" * 64
    with pytest.raises(ValueError, match="approval_mismatch"):
        host.review_copy(args)
    args.approval = receipt["approval_sha256"]
    assert host.review_copy(args)["status"] == "adopted" and (args.out / "new").read_bytes() == b"2"
    args.action, args.out = "revert", tmp_path / "restored"
    assert (
        host.review_copy(args)["status"] == "reverted" and (args.out / "old").read_bytes() == b"1"
    )
