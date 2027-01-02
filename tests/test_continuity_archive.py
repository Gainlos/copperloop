from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.continuity import checkpoint, verification
from copperloop.continuity.client import Client

F = Path(__file__).resolve().parents[1] / "docs/evaluation/v48"


def test_durable_pending_request_rejects_external_head_rollback_and_tamper(tmp_path):
    c = Client("2" * 64)
    c.prepare("first", "draft", {})
    request = c.send()
    first = checkpoint.save(tmp_path, c)
    assert checkpoint.save(tmp_path, c) == first
    assert c.send() == request
    second = checkpoint.save(tmp_path, c)
    assert second != first
    restored = checkpoint.restore(tmp_path, second)
    assert restored.attempts == 2 and restored.send() == request
    with pytest.raises(ValueError, match="send_limit"):
        restored.send()
    (tmp_path / (second + ".json")).write_bytes((tmp_path / (first + ".json")).read_bytes())
    with pytest.raises(ValueError, match="checkpoint_drift"):
        checkpoint.restore(tmp_path, second)
    with pytest.raises(ValueError, match="checkpoint_digest"):
        checkpoint.restore(tmp_path, "../checkpoint")


@pytest.fixture(scope="module")
def data():
    return parse((F / "measurements.json").read_bytes())


def test_outcomes_are_not_approval_or_agent_scores():
    report = verification.load(F)
    totals = report["totals"]
    assert totals["outcomes"] == dict(pending=8, blocked=1, manual_reconciliation=1)
    assert totals["native_pass"] == 9 and totals["unique_designs"] == 1
    assert totals["approved"] == totals["model_calls"] == 0
    assert totals["acknowledged"] + 1 == totals["committed"] == 46
    assert totals["requests"] == totals["sends"] + totals["probes"]
    assert totals["sends"] == totals["acknowledged"] + totals["losses"]
    assert totals["charged_stale_errors"] == 9


@pytest.mark.parametrize(
    ("key", "edit", "expected"),
    [
        ("lost_edit", "reply", "exchange_mismatch"),
        ("mixed", "pin", "exchange_mismatch"),
        ("pending_edit", "observed", "exchange_mismatch"),
        ("missing_test", "blockers", "session_outcome"),
        ("lost_error", "diagnostics", "probe_mismatch"),
        ("lost_submission", "projection", "session_outcome"),
        ("limit", "acknowledged", "session_outcome"),
        ("clean", "final", "unverified_head"),
    ],
)
def test_rejects_forged_recovery_transcript(data, key, edit, expected):
    row = deepcopy(data["cases"][key])
    if edit == "reply":
        row["events"][2]["reply"]["response"]["revision"] += 1
    elif edit == "pin":
        row["events"][1]["pin"] = row["events"][2]["pin"]
    elif edit == "observed":
        row["events"][1]["observed"]["committed"] += 1
    elif edit == "blockers":
        row["review"]["blockers"] = []
    elif edit == "diagnostics":
        del row["diagnostics"]["stale"]
    elif edit == "projection":
        row["review"]["projection"]["approved"] = True
    elif edit == "acknowledged":
        row["acknowledged"] += 1
    else:
        row["final"]["remaining"] -= 1
    reference = parse((F.parent / "v42/measurements.json").read_bytes())["cases"]["lowpass"]
    with pytest.raises(ValueError, match=expected):
        verification.check(key, row, reference)


def test_unique_sessions_and_policy_binding(data):
    copy = deepcopy(data)
    copy["cases"]["mixed"]["session"] = copy["cases"]["clean"]["session"]
    with pytest.raises(ValueError, match="reused_session"):
        verification.summarize(F, copy)
    with pytest.raises(ValueError, match="policy_binding"):
        verification.summarize(F, dict(data, policy="0" * 64))
