import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, digest
from copperloop.continuity import journal
from copperloop.extension import controls
from copperloop.studio import ledger, probe, tools

AR = Path(__file__).resolve().parents[1] / "docs/evaluation/v42"


@pytest.fixture
def start(tmp_path, monkeypatch):
    pcb = b"test board"
    monkeypatch.setattr(tools, "BOARD_SHA256", digest(pcb))
    p = tmp_path / "ops"
    meta = journal.initialize(
        p, pcb, (AR / "BRIEF.md").read_bytes(), controls.drawings()["nominal"]
    )
    return p, meta["session"]


def action(session, key="one", previous=None, tool="edit", **args):
    return dict(session=session, op_id=key, previous=previous or session, tool=tool, args=args)


def edit(session):
    return action(session, revision=0, values={"R101": "47k"})


def test_retry_charges_an_edit_once_and_invalid_revision_once(start):
    root, key = start
    request = edit(key)
    first = journal.dispatch(root, key, request)
    assert first["response"]["revision"] == 1
    assert first["request_sha256"] == digest(canonical(request))
    assert first["head"] == digest(canonical({k: v for k, v in first.items() if k != "head"}))
    assert first == journal.dispatch(root, key, request)
    assert journal.dispatch(root, key, dict(request, op_id="two")) == {"error": "stale_head"}
    assert journal.dispatch(
        root, key, dict(request, args=dict(revision=0, values={"R101": "39k"}))
    ) == {"error": "operation_conflict"}
    stale = journal.dispatch(root, key, dict(request, op_id="two", previous=first["head"]))
    assert stale["response"]["error"] == "stale_revision"
    assert stale["response"]["revision"] == 1
    assert stale["response"]["remaining"] == 30
    assert journal.dispatch(root, key, request) == {"error": "receipt_superseded"}
    with pytest.raises(ValueError, match="stale_head"):
        journal.status(root, key, first["head"])
    assert journal.status(root, key, stale["head"])["sequence"] == 2


def test_review_is_a_distinct_ledger_and_cannot_approve(start, tmp_path):
    root, key = start
    q = edit(key)
    with pytest.raises(ValueError, match="submission_required"):
        journal.seal(root, key, key, tmp_path / "unready")
    first = journal.dispatch(root, key, q)
    tested = journal.dispatch(
        root, key, action(key, "two", first["head"], "self_test", revision=1, plan=probe.standard())
    )
    request = action(key, "three", tested["head"], "submit", revision=1)
    end = journal.dispatch(root, key, request)
    assert journal.dispatch(root, key, request) == end
    assert journal.dispatch(root, key, action(key, "four", end["head"], "draft")) == dict(
        error="already_submitted"
    )
    seal = journal.seal(root, key, end["head"], tmp_path / "stage")
    assert not seal["approved"] and seal["calls"] == 3
    assert seal["head"] != seal["studio_head"]
    dialog, _, _, events = ledger.open_session(tmp_path / "stage", seal["studio_head"])
    assert len(events) == 3 and dialog.design == controls.lowpass() and dialog.latest["passed"]


@pytest.mark.parametrize("reuse", [True, False])
def test_racing_writers_cannot_advance_twice(start, reuse):
    root, key = start
    request = edit(key)

    def send(i):
        data = request if reuse else dict(request, op_id=str(i))
        return journal.dispatch(root, key, data)

    with ThreadPoolExecutor(max_workers=6) as pool:
        answers = list(pool.map(send, range(12)))
    receipts = [a for a in answers if "head" in a]
    assert len(receipts) == (12 if reuse else 1)
    assert all(row == receipts[0] for row in receipts)
    assert all(item.get("error") in (None, "stale_head") for item in answers)
    assert journal.status(root, key, receipts[0]["head"])["remaining"] == 31


def test_rejected_input_and_stale_session_are_unbilled(start):
    root, key = start
    bad = action(key, revision=True, values={"R101": "47k"})
    with pytest.raises(ValueError, match="edit.revision.expected_integer"):
        journal.dispatch(root, key, bad)
    assert journal.dispatch(root, key, edit("0" * 64)) == dict(error="wrong_session")
    assert journal.status(root, key, key)["remaining"] == 32


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("UPDATE operations SET receipt=x'01'", "receipt_drift"),
        ("UPDATE operations SET op_id='other'", "operation_drift"),
        ("DELETE FROM operations", "stale_head"),
        ("ALTER TABLE operations ADD COLUMN extra TEXT", "journal_schema"),
        ("UPDATE operations SET seq=3", "sequence_drift"),
    ],
)
def test_integrity_checks_survive_reopening(start, sql, reason):
    root, key = start
    rec = journal.dispatch(root, key, edit(key))
    db = sqlite3.connect(root / journal.DB)
    with db:
        db.execute(sql)
    db.close()
    with pytest.raises(ValueError, match=reason):
        journal.status(root, key, rec["head"])


def test_linked_database_rejected_before_connect(start, tmp_path):
    root, key = start
    dest = tmp_path / "elsewhere"
    file = root / journal.DB
    file.rename(dest)
    file.symlink_to(dest)
    with pytest.raises(ValueError, match="journal_link"):
        journal.status(root, key, key)


def test_32_call_limit_even_with_duplicate_requests(start):
    root, key = start
    head = key
    for i in range(32):
        query = action(key, str(i), head, "draft")
        event = journal.dispatch(root, key, query)
        head = event["head"]
        assert event["sequence"] == i + 1
    assert journal.dispatch(root, key, query) == event
    assert journal.dispatch(root, key, action(key, "limit", head, "draft")) == dict(
        error="budget_exhausted"
    )
    assert journal.status(root, key, head)["remaining"] == 0
