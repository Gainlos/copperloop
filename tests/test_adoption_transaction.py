"""Only invented bytes, deterministic checks and private temporary destinations."""

import json
import os
from hashlib import sha256

import pytest

from copperloop.adoption import transaction as tx
from copperloop.blind.workorder import canonical
from copperloop.revision import core

TASK = "synthetic-cc"
PCB = "project/layout/board.kicad_pcb"
FIX = "fixture.json"
BASE = {PCB: b"legacy\r\n220k\x00", "project/LICENSE": b"local", FIX: b'{"wait":1}\n'}
TIMING = BASE | {FIX: b'{"wait":3}\n'}
BOTH = TIMING | {PCB: b"legacy\r\n390k\x00"}


def files(root):
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}


def proof(before, after):
    return {"eligible": True, "attempt": 1, "checks": [{"task": TASK, "score": 0.25}]}


def digest(bundle):
    return sha256(canonical({k: sha256(v).hexdigest() for k, v in bundle.items()})).hexdigest()


def failed(run):
    return [json.loads(p.read_bytes()) for p in run.glob("failure-*.json")]


@pytest.fixture
def clock(monkeypatch):
    now = [900]
    monkeypatch.setattr(core, "_now", lambda: now[0])
    return now


@pytest.fixture
def session(tmp_path, clock):
    run = tmp_path / "first"
    token = tx.stage(TASK, BASE, BOTH, proof, run, ttl_seconds=20)["approval_sha256"]
    return run, token


def choose(
    run,
    token,
    out,
    *,
    action="approve",
    task=TASK,
    before=BASE,
    after=BOTH,
    verify=proof,
    protected=(),
):
    return tx.decide(
        task, before, after, verify, run, out, action=action, approval=token, protected=protected
    )


@pytest.mark.parametrize("new", [TIMING, BOTH, BASE | {PCB: BOTH[PCB]}])
def test_adopt_and_revert_to_independent_copies(tmp_path, clock, new):
    calls = []

    def check(before, after):
        calls.append((before, after))
        return proof(before, after)

    run, out, restored = (tmp_path / n for n in ("approval", "adopted", "restored"))
    result = tx.stage(TASK, BASE, new, check, run)
    token = result["approval_sha256"]
    assert result["status"] == "pending" and result["expires"] == 1800
    assert result["changes"] == {
        "fixture_changed": new[FIX] != BASE[FIX],
        "project_files": [PCB] if new[PCB] != BASE[PCB] else [],
    }
    assert result["evidence"] == proof(BASE, new)
    assert sha256((run / "review/proposal.json").read_bytes()).hexdigest() == token
    receipt = choose(run, token, out, after=new, verify=check)
    assert calls == [(BASE, new), (BASE, new)]
    assert all(a is not BASE and b is not new for a, b in calls)
    assert receipt["status"] == "adopted" and receipt["selected"] == "candidate"
    assert files(out) == new and receipt["export_sha256"] == digest(new)
    assert (run / "review/decision.json").read_bytes() == canonical(receipt)
    # Restore from the verified original, even if the candidate and installed
    # copy are lost and the old approval window has elapsed.
    (run / "review/candidate" / FIX).unlink()
    (out / FIX).write_bytes(b"locally edited")
    clock[0] = 3000
    rollback = tx.revert(run, restored, approval=token)
    assert rollback["status"] == "reverted" and rollback["export_sha256"] == digest(BASE)
    assert files(restored) == BASE and (out / FIX).read_bytes() == b"locally edited"
    with pytest.raises(tx.TransactionError, match="already_reverted"):
        tx.revert(run, tmp_path / "extra", approval=token)
    assert not (tmp_path / "extra").exists()


@pytest.mark.parametrize("eligible", [False, True])
def test_identical_is_report_only(tmp_path, eligible):
    run = tmp_path / "nochange"
    result = tx.stage(TASK, BASE, BASE, lambda a, b: {"eligible": eligible}, run)
    assert result["approval_sha256"] is None
    assert result["status"] == ("retained" if eligible else "blocked")
    assert not (run / "review").exists()
    assert json.loads((run / "report.json").read_bytes()) == result
    assert result["package_sha256"] == digest(BASE)
    with pytest.raises(tx.TransactionError):
        choose(run, None, tmp_path / "out", after=BASE)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "eligible,action,t,status",
    [
        (True, "reject", 900, "rejected"),
        (True, "approve", 920, "expired"),
        (True, "approve", 899, "expired"),
        (False, "approve", 915, "blocked"),
        (False, "reject", 915, "rejected"),
    ],
)
def test_one_decision_without_adoption(tmp_path, clock, eligible, action, t, status):
    run, out = tmp_path / "review", tmp_path / "export"

    def check(a, b):
        return {"eligible": eligible}

    result = tx.stage(TASK, BASE, BOTH, check, run, ttl_seconds=20)
    assert result["status"] == ("pending" if eligible else "blocked")
    token = result["approval_sha256"]
    clock[0] = t
    receipt = choose(run, token, out, action=action, verify=check)
    assert receipt["status"] == status and receipt["selected"] == "original"
    assert files(out) == BASE and receipt["export_sha256"] == digest(BASE)
    with pytest.raises(tx.TransactionError, match="already_decided"):
        choose(run, token, tmp_path / "other")
    with pytest.raises(tx.TransactionError, match="nothing_to_revert"):
        tx.revert(run, tmp_path / "restore", approval=token)
    assert not (tmp_path / "other").exists() and not (tmp_path / "restore").exists()
    assert len(failed(run)) == 2


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_cross_order_and_wrong_external_approval(tmp_path, session, action):
    run, token = session
    out = tmp_path / "out"
    other = tx.stage(TASK, BASE, BOTH, proof, tmp_path / "other")["approval_sha256"]
    assert other != token
    for wrong in (None, True, "", "0" * 64, other):
        with pytest.raises(tx.TransactionError, match="approval"):
            choose(run, wrong, out, action=action)
    with pytest.raises(tx.TransactionError, match="task_mismatch"):
        choose(run, token, out, action=action, task="different-board")
    assert not out.exists() and len(failed(run)) == 6
    assert choose(run, token, out)["status"] == "adopted"


@pytest.mark.parametrize(
    "variant",
    [
        {"before": BASE | {FIX: b'{"wait":2}'}},
        {"after": BOTH | {FIX: b'{"wait":4}'}},
        {"after": BOTH | {PCB: b"changed inactive channel"}},
        {"before": BASE | {PCB: b"changed original board"}},
        {"verify": lambda a, b: {"eligible": False}},
        {"verify": lambda a, b: proof(a, b) | {"attempt": 2}},
    ],
)
def test_stale_live_source_or_inspection(session, tmp_path, variant):
    run, token = session
    with pytest.raises(tx.TransactionError, match="stale_review"):
        choose(run, token, tmp_path / "out", **variant)
    assert not (tmp_path / "out").exists() and not (run / "review/decision.claim").exists()
    assert failed(run) == [{"operation": "decide", "time": 900, "issue": "stale_review"}]


@pytest.mark.parametrize("action", [None, False, "", "accept", "Approve", ["approve"]])
def test_intent_must_be_explicit(session, tmp_path, action):
    run, token = session
    with pytest.raises(tx.TransactionError, match="action"):
        choose(run, token, tmp_path / "out", action=action)


@pytest.mark.parametrize("snapshot", ["original", "candidate"])
@pytest.mark.parametrize("kind", ["file", "symlink", "hardlink", "extra"])
def test_tampered_frozen_bundle(tmp_path, session, snapshot, kind):
    run, token = session
    path = run / "review" / snapshot / FIX
    if kind == "file":
        path.write_bytes(b"tampered")
    if kind in ("symlink", "hardlink"):
        other = tmp_path / "outside"
        other.write_bytes(path.read_bytes())
        path.unlink()
        if kind == "symlink":
            path.symlink_to(other)
        else:
            os.link(other, path)
    if kind == "extra":
        (path.parent / "unknown").write_bytes(b"new")
    with pytest.raises(tx.TransactionError):
        choose(run, token, tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("where", ["proposal", "claim", "decision", "original"])
def test_restore_rechecks_frozen_records_and_copy(session, tmp_path, where):
    run, token = session
    choose(run, token, tmp_path / "out")
    relative = {
        "proposal": "proposal.json",
        "claim": "decision.claim",
        "decision": "decision.json",
        "original": "original/fixture.json",
    }
    target = run / "review" / relative[where]
    target.write_bytes(b"{}\n")
    with pytest.raises(tx.TransactionError):
        tx.revert(run, tmp_path / "rollback", approval=token)
    assert not (tmp_path / "rollback").exists()


def test_no_overwrite_or_protected_destination(session, tmp_path):
    run, token = session
    existing = tmp_path / "owned"
    existing.mkdir()
    (existing / "keep").write_bytes(b"data")
    alias = tmp_path / "alias"
    alias.symlink_to(existing, target_is_directory=True)
    with pytest.raises(tx.TransactionError, match="output_exists"):
        tx.stage(TASK, BASE, BOTH, proof, existing)
    with pytest.raises(tx.TransactionError, match="protected_destination"):
        tx.stage(TASK, BASE, BOTH, proof, alias / "folder", protected=(existing,))
    for out in (run / "inside", existing, alias, alias / "descendant"):
        with pytest.raises(tx.TransactionError):
            choose(run, token, out, protected=(existing,))
    choose(run, token, tmp_path / "new")
    for out in (existing, alias / "other", run / "restore"):
        with pytest.raises(tx.TransactionError):
            tx.revert(run, out, approval=token, protected=(existing,))
    assert files(existing) == {"keep": b"data"}


@pytest.mark.parametrize(
    "bad",
    [
        {FIX: b"{}"},
        {PCB: b"board"},
        BASE | {"unexpected": b"extra"},
        BASE | {"project/../x": b"value"},
        BASE | {"project//x": b"value"},
        BASE | {"project/link\\x": b"value"},
        BASE | {"project/layout": b"value"},
        BASE | {"project/Layout/other": b"value"},
        BASE | {"project/License": b"value"},
        BASE | {"project/alias\n": b"value"},
        BASE | {PCB: "not bytes"},
        BASE | {"project/extra": b"value"},
    ],
)
def test_malformed_or_divergent_package(tmp_path, bad):
    run = tmp_path / "bad"
    with pytest.raises(tx.TransactionError):
        tx.stage(TASK, BASE, bad, proof, run)
    assert len(failed(run)) == 1 and not (run / "review").exists()


@pytest.mark.parametrize(
    "result",
    [
        None,
        True,
        {},
        {"eligible": 1},
        {"eligible": True, "x": float("nan")},
        {"eligible": True, "x": (1, 2)},
        {"eligible": True, 1: "key"},
    ],
)
def test_evidence_must_be_normalized(session, result, tmp_path):
    run, token = session
    with pytest.raises(tx.TransactionError, match="invalid_evidence"):
        choose(run, token, tmp_path / "out", verify=lambda a, b: result)


def test_verification_failure_preserves_record_without_leaking(tmp_path, session):
    run, token = session

    def error(a, b):
        raise ValueError("/untrusted/source/path")

    def mutation(a, b):
        a.clear()
        return proof(a, b)

    for check, reason in [(error, "verification_failed"), (mutation, "verifier_mutation")]:
        with pytest.raises(tx.TransactionError, match=reason):
            choose(run, token, tmp_path / "out", verify=check)
    assert len(failed(run)) == 2 and BASE[PCB].startswith(b"legacy")
    assert not any(b"untrusted" in v for v in files(run).values())
    assert not (tmp_path / "out").exists()
    assert choose(run, token, tmp_path / "out")["status"] == "adopted"


def test_interrupted_export_keeps_claim_and_failure_no_choice_switch(
    tmp_path, session, monkeypatch
):
    run, token = session
    out = tmp_path / "unfinished"

    def fail(destination, selected):
        destination.mkdir()
        (destination / FIX).write_bytes(selected[FIX])
        raise OSError("sensitive path")

    monkeypatch.setattr(core, "_write_snapshot", fail)
    with pytest.raises(tx.TransactionError, match="storage_failure"):
        choose(run, token, out)
    assert (run / "review/decision.claim").is_file()
    assert not (run / "review/decision.json").exists()
    assert failed(run)[0]["issue"] == "storage_failure"
    with pytest.raises(tx.TransactionError, match="already_decided"):
        choose(run, token, tmp_path / "other", action="reject")
    with pytest.raises(tx.TransactionError):
        tx.revert(run, tmp_path / "restore", approval=token)
    assert not (tmp_path / "restore").exists()


@pytest.mark.parametrize("ttl", [False, 0, 86401, 1.0, None])
def test_bad_lifetime_is_recorded(tmp_path, ttl):
    run = tmp_path / "bad-ttl"
    with pytest.raises(tx.TransactionError, match="invalid_ttl"):
        tx.stage(TASK, BASE, TIMING, proof, run, ttl_seconds=ttl)
    assert failed(run)[0]["issue"] == "invalid_ttl"


def test_expiration_checked_after_expensive_verification(tmp_path, clock, session):
    run, token = session

    def expensive(a, b):
        clock[0] = 921
        return proof(a, b)

    result = choose(run, token, tmp_path / "out", verify=expensive)
    assert result["status"] == "expired" and files(tmp_path / "out") == BASE


def test_unsafe_intermediate_paths_never_created(tmp_path, session):
    run, token = session
    source = tmp_path / "source"
    source.mkdir()
    out = source / "artifact" / ".." / ".." / "new"
    with pytest.raises(tx.TransactionError, match="invalid_destination"):
        choose(run, token, out, protected=(source,))
    assert not (source / "artifact").exists() and not (tmp_path / "new").exists()


def test_dont_write_failure_into_unknown_session(tmp_path):
    foreign = tmp_path / "other"
    foreign.mkdir()
    (foreign / "session.json").write_bytes(b'{"policy":"other"}\n')
    before = files(foreign)
    with pytest.raises(tx.TransactionError):
        choose(foreign, "0" * 64, tmp_path / "out")
    assert files(foreign) == before


def test_interrupted_restore_is_terminal_and_retains_failed_operation(
    session, tmp_path, monkeypatch
):
    run, token = session
    choose(run, token, tmp_path / "out")

    def fail(destination, selected):
        raise OSError("internal path")

    monkeypatch.setattr(core, "_write_snapshot", fail)
    with pytest.raises(tx.TransactionError, match="storage_failure"):
        tx.revert(run, tmp_path / "attempt", approval=token)
    assert (run / "review/reversion.claim").exists()
    assert not (run / "review/reversion.json").exists()
    assert failed(run)[0]["operation"] == "revert"
    with pytest.raises(tx.TransactionError, match="already_reverted"):
        tx.revert(run, tmp_path / "other", approval=token)
