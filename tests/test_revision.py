"""One-shot approval and rollback contracts shared by development adapters."""

import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.revision import core, runner, t00
from copperloop.workbench.runner import fixtures

native = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="Requires KiCad 10")


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def command(*args):
    parser = argparse.ArgumentParser()
    runner.arguments(parser.add_subparsers(dest="command", required=True))
    return runner.main(parser.parse_args(["revision", *map(str, args)]))


@pytest.fixture
def review():
    return core.Review(
        task="development",
        policy="test",
        original={"project/source.txt": b"1", "bom.csv": b"old"},
        candidate={"project/source.txt": b"2", "bom.csv": b"new"},
        context={"rules": 1},
        before={"status": "issues"},
        after={"status": "clean"},
        changes={"cost": -1},
    )


@pytest.mark.parametrize(
    "field", ["original", "candidate", "context", "changes", "after", "before"]
)
def test_stale_fingerprint_and_changed_review(tmp_path, review, field):
    run, out = tmp_path / "run", tmp_path / "out"
    sha = core.stage(review, run)["approval_sha256"]
    other = core.stage(review, tmp_path / "parallel")["approval_sha256"]
    assert sha != other
    with pytest.raises(core.RevisionError, match="approval_mismatch"):
        core.decide(review, run, out, approval=other)
    changed = replace(
        review,
        **{
            field: {
                **getattr(review, field),
                "extra": b"1" if field in ("original", "candidate") else 1,
            }
        },
    )
    with pytest.raises(core.RevisionError, match="stale_review"):
        core.decide(changed, run, out, approval=sha)
    assert not out.exists() and not (run / "decision.claim").exists()


@pytest.mark.parametrize("outcome", ["rejected", "expired", "blocked"])
def test_retain_draft_and_consume_decision(tmp_path, review, monkeypatch, outcome):
    run, out = tmp_path / "run", tmp_path / "out"
    monkeypatch.setattr(core, "_now", lambda: 1234)
    if outcome == "blocked":
        review = replace(review, after={"status": "issues"})
    staged = core.stage(review, run, ttl_seconds=5)
    sha = staged["approval_sha256"]
    if outcome == "expired":
        monkeypatch.setattr(core, "_now", lambda: staged["expires"])
    decision = core.decide(review, run, out, approval=None if outcome == "rejected" else sha)
    assert decision["status"] == outcome and decision["selected"] == "original"
    assert snapshot(out) == review.original
    with pytest.raises(core.RevisionError, match="already_decided"):
        core.decide(review, run, tmp_path / "retry", approval=sha)
    with pytest.raises(core.RevisionError, match="nothing_to_revert"):
        core.revert(run, tmp_path / "restore", approval=sha)


def test_simultaneous_decisions_export_once(tmp_path, review):
    run = tmp_path / "run"
    sha = core.stage(review, run)["approval_sha256"]

    def decide(name):
        try:
            return core.decide(review, run, tmp_path / name, approval=sha)["status"]
        except core.RevisionError:
            return "refused"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(decide, ("one", "two"))) == ["adopted", "refused"]
    assert sum((tmp_path / name).exists() for name in ("one", "two")) == 1


def test_snapshot_integrity_approval_and_restore(tmp_path, review):
    run, out = tmp_path / "run", tmp_path / "out"
    sha = core.stage(review, run)["approval_sha256"]
    path = run / "candidate" / "bom.csv"
    path.write_bytes(b"changed")
    with pytest.raises(core.RevisionError, match="changed_snapshot"):
        core.decide(review, run, out, approval=sha)
    path.write_bytes(review.candidate["bom.csv"])
    core.decide(review, run, out, approval=sha)
    assert snapshot(out) == review.candidate
    path.unlink()  # Restoration relies only on the approved first-draft bytes.
    restored = tmp_path / "restored"
    with pytest.raises(core.RevisionError, match="approval_mismatch"):
        core.revert(run, restored, approval="0" * 64)
    original = run / "original" / "bom.csv"
    original.write_bytes(b"bad")
    with pytest.raises(core.RevisionError, match="changed_snapshot"):
        core.revert(run, restored, approval=sha)
    original.write_bytes(review.original["bom.csv"])
    assert core.revert(run, restored, approval=sha)["status"] == "reverted"
    assert snapshot(restored) == review.original
    with pytest.raises(core.RevisionError, match="already_reverted"):
        core.revert(run, tmp_path / "retry", approval=sha)


def test_unsafe_inputs_do_not_issue_approval(tmp_path, review):
    with pytest.raises(core.RevisionError, match="invalid_ttl"):
        core.stage(review, tmp_path / "bad", ttl_seconds=0)
    with pytest.raises(core.RevisionError, match="invalid_artifact"):
        core.stage(replace(review, original={"../outside": b"1"}), tmp_path / "bad")
    protected = replace(review, protected=(tmp_path,))
    with pytest.raises(core.RevisionError, match="protected_destination"):
        core.stage(protected, tmp_path / "bad")
    assert not list(tmp_path.iterdir())


def test_reject_proposal_tamper_even_when_diagnostics_unchanged(tmp_path, review):
    run, out = tmp_path / "run", tmp_path / "out"
    sha = core.stage(review, run)["approval_sha256"]
    path = run / "proposal.json"
    proposal = parse(path.read_bytes())
    proposal["envelope"]["expires"] += 1
    path.write_bytes(canonical(proposal))
    with pytest.raises(core.RevisionError, match="approval_mismatch"):
        core.decide(review, run, out, approval=sha)
    assert not out.exists()


def test_private_paths_never_reach_cli_log(tmp_path, capsys):
    assert command("stage", tmp_path / "private", tmp_path / "candidate", "--out", tmp_path) == 2
    captured = capsys.readouterr()
    assert not captured.out and str(tmp_path) not in captured.err
    assert json.loads(captured.err)["status"] == "error"


@native
@pytest.mark.parametrize("scenario", ["short", "clearance", "open"])
def test_t00_native_revision_roundtrip(tmp_path, capsys, scenario):
    root, run = tmp_path / "cases", tmp_path / "run"
    fixtures(root)
    delivery, candidate = root / scenario, root / "clean" / "design.json"
    first = snapshot(delivery)
    assert command("stage", delivery, candidate, "--out", run) == 0
    approval = parse(capsys.readouterr().out)["approval_sha256"]
    raw = (run / "proposal.json").read_bytes()
    proposal = parse(raw)
    assert digest(raw) == approval
    assert proposal["before"]["status"] == "issues" and proposal["after"]["status"] == "clean"
    assert not proposal["changes"]["protected_changes"]
    assert str(tmp_path).encode() not in raw
    out, restored = tmp_path / "export", tmp_path / "restore"
    assert command("decide", delivery, candidate, run, "--approve", approval, "--out", out) == 0
    assert parse(capsys.readouterr().out)["status"] == "adopted"
    assert snapshot(out) == snapshot(root / "clean")
    assert command("revert", run, "--out", restored, "--approve", approval) == 0
    assert snapshot(restored) == snapshot(delivery) == first


@native
def test_t00_blocks_nonrouting_and_noop(tmp_path):
    root = tmp_path / "cases"
    fixtures(root)
    candidate = parse((root / "clean" / "design.json").read_bytes())
    candidate["bom"]["R1"] = "100R"
    file = tmp_path / "change.json"
    file.write_bytes(canonical(candidate))
    review = t00.review(root / "open", file)
    assert review.after["status"] == "clean"
    assert core.stage(review, tmp_path / "run")["blockers"] == ["changed_bom"]
    review = t00.review(root / "clean", root / "clean" / "design.json")
    blocked = core.stage(review, tmp_path / "noop")["blockers"]
    assert set(blocked) == {"no_board_change", "clean_draft", "unchanged"}
