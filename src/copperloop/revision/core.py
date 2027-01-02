"""One local proposal, one explicit decision and an optional byte-for-byte restore.

Adapters rerun public checks before each decision. No source paths are persisted.
The caller retains the approval fingerprint outside the editable run directory.
"""

import secrets
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..blind.workorder import canonical, digest, parse

PROTOCOL = "copperloop-revision-1"


class RevisionError(ValueError):
    """A fixed, path-free reason suitable for the command log."""


@dataclass(frozen=True)
class Review:
    task: str
    policy: str
    original: dict[str, bytes]
    candidate: dict[str, bytes]
    context: dict
    before: dict
    after: dict
    changes: dict
    blockers: tuple[str, ...] = ()
    protected: tuple[Path, ...] = ()  # Local destination guards only.


def _now():
    return int(time.time())


def _require(ok, code):
    if not ok:
        raise RevisionError(code)


def _fresh(folder, protected):
    _require(not folder.is_symlink() and not folder.exists(), "output_exists")
    for source in protected:
        _require(not folder.resolve().is_relative_to(source.resolve()), "protected_destination")


def _index(files):
    _require(bool(files), "empty_snapshot")
    result = {}
    for name, data in files.items():
        path = PurePosixPath(name)
        _require(
            path.parts
            and not path.is_absolute()
            and str(path) == name
            and ".." not in path.parts
            and "\\" not in name
            and ":" not in name
            and "\x00" not in name
            and isinstance(data, bytes),
            "invalid_artifact",
        )
        result[name] = digest(data)
    return result


def _read_snapshot(root, index):
    _require(not root.is_symlink() and root.is_dir(), "missing_snapshot")
    files = {}
    for path in root.rglob("*"):
        _require(not path.is_symlink(), "linked_snapshot")
        if path.is_dir():
            continue
        name = path.relative_to(root).as_posix()
        _require(name in index and path.is_file() and path.stat().st_nlink == 1, "changed_snapshot")
        files[name] = path.read_bytes()
    _require(_index(files) == index, "changed_snapshot")
    return files


def _write_snapshot(root, files):
    root.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as stream:
            stream.write(data)
    _read_snapshot(root, _index(files))


def _write_record(path, record):
    with path.open("xb") as stream:
        stream.write(canonical(record))


def _read_record(path):
    _require(
        not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1,
        "missing_or_linked_record",
    )
    raw = path.read_bytes()
    data = parse(raw)
    _require(isinstance(data, dict) and raw == canonical(data), "invalid_record")
    return data


def _proposal(review, envelope):
    blockers = list(review.blockers)
    original, candidate = _index(review.original), _index(review.candidate)
    _require(review.before.get("status") in ("clean", "issues"), "invalid_draft_check")
    _require(review.after.get("status") in ("clean", "issues"), "invalid_candidate_check")
    if original == candidate:
        blockers.append("unchanged")
    if review.after["status"] != "clean":
        blockers.append("candidate_issues")
    return {
        "protocol": PROTOCOL,
        "envelope": envelope,
        "task": review.task,
        "policy": review.policy,
        "original": original,
        "candidate": candidate,
        "context": review.context,
        "before": review.before,
        "after": review.after,
        "changes": review.changes,
        "blockers": sorted(set(blockers)),
    }


def stage(review: Review, run: Path, *, ttl_seconds: int = 900):
    """Freeze both complete exports and the adapter's before/after inspection."""
    _fresh(run, review.protected)
    _require(type(ttl_seconds) is int and 1 <= ttl_seconds <= 86400, "invalid_ttl")
    now = _now()
    envelope = dict(nonce=secrets.token_hex(16), created=now, expires=now + ttl_seconds)
    proposal = _proposal(review, envelope)
    approval = digest(canonical(proposal))
    run.mkdir(parents=True, exist_ok=False)
    _write_snapshot(run / "original", review.original)
    _write_snapshot(run / "candidate", review.candidate)
    _write_record(run / "proposal.json", proposal)
    return dict(
        task=review.task,
        status="blocked" if proposal["blockers"] else "pending",
        approval_sha256=approval,
        expires=envelope["expires"],
        blockers=proposal["blockers"],
    )


def _load(run, approval):
    _require(run.is_dir() and not run.is_symlink(), "missing_run")
    proposal = _read_record(run / "proposal.json")
    _require(proposal.get("protocol") == PROTOCOL, "invalid_protocol")
    envelope = proposal.get("envelope")
    _require(
        isinstance(envelope, dict)
        and type(envelope.get("created")) is int
        and type(envelope.get("expires")) is int
        and 1 <= envelope["expires"] - envelope["created"] <= 86400
        and isinstance(envelope.get("nonce"), str)
        and len(envelope["nonce"]) == 32,
        "invalid_envelope",
    )
    fingerprint = digest(canonical(proposal))
    if approval is not None:
        _require(approval == fingerprint, "approval_mismatch")
    return proposal, fingerprint


def _export(run, name, receipt, out, files):
    # Reserve the operation before any export. Interrupted exports cannot be retried
    # with a different choice. Only a completed record admits a restore.
    claim = run / (name + ".claim")
    error = "already_decided" if name == "decision" else "already_reverted"
    _require(not (run / (name + ".json")).exists(), error)
    try:
        _write_record(claim, receipt)
    except FileExistsError as exc:
        raise RevisionError(error) from exc
    _write_snapshot(out, files)
    _write_record(run / (name + ".json"), receipt)
    return receipt


def decide(review: Review, run: Path, out: Path, *, approval: str | None):
    """Resolve the run once. Pass a freshly recomputed Review, never a cached one."""
    _fresh(out, (run, *review.protected))
    proposal, fingerprint = _load(run, approval)
    _require(not (run / "decision.claim").exists(), "already_decided")
    envelope = proposal["envelope"]
    fresh = _proposal(review, envelope)
    _require(digest(canonical(fresh)) == fingerprint, "stale_review")
    original = _read_snapshot(run / "original", fresh["original"])
    candidate = _read_snapshot(run / "candidate", fresh["candidate"])
    now = _now()
    if approval is None:
        status = "rejected"
    elif not envelope["created"] <= now < envelope["expires"]:
        status = "expired"
    elif fresh["blockers"]:
        status = "blocked"
    else:
        status = "adopted"
    selected = "candidate" if status == "adopted" else "original"
    receipt = dict(
        task=review.task,
        status=status,
        selected=selected,
        decided=now,
        approval_sha256=fingerprint,
        export_sha256=digest(canonical(fresh[selected])),
    )
    return _export(
        run, "decision", receipt, out, candidate if selected == "candidate" else original
    )


def revert(run: Path, out: Path, *, approval: str):
    """Restore the frozen first draft even if the candidate or live inputs are lost."""
    _fresh(out, (run,))
    _require(bool(approval), "missing_approval")
    proposal, fingerprint = _load(run, approval)
    decision = _read_record(run / "decision.json")
    _require(
        decision == _read_record(run / "decision.claim")
        and decision.get("status") == "adopted"
        and decision.get("approval_sha256") == fingerprint
        and decision.get("selected") == "candidate"
        and decision.get("task") == proposal["task"]
        and type(decision.get("decided")) is int
        and proposal["envelope"]["created"] <= decision["decided"] < proposal["envelope"]["expires"]
        and not proposal["blockers"]
        and decision.get("export_sha256") == digest(canonical(proposal["candidate"])),
        "nothing_to_revert",
    )
    original = _read_snapshot(run / "original", proposal["original"])
    receipt = dict(
        task=proposal["task"],
        status="reverted",
        selected="original",
        reverted=_now(),
        approval_sha256=fingerprint,
        export_sha256=digest(canonical(proposal["original"])),
    )
    return _export(run, "reversion", receipt, out, original)
