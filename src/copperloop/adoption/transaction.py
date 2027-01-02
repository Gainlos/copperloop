"""Review a project + fixture as one local copy-only transaction.

The host keeps approval_sha256 outside the editable session directory and
provides a deterministic trusted verify(before, after) on each inspection.
Only this adapter defines business eligibility. This module does no CAD work.
"""

import math
import re
import secrets
import unicodedata
from pathlib import Path

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.revision import core

POLICY = "copperloop-project-fixture-1"
_MARKER = {"policy": POLICY}


class TransactionError(ValueError):
    """A fixed reason code with no source paths or callback trace."""


def _need(ok, code):
    if not ok:
        raise TransactionError(code)


def _destination(path):
    try:
        folder = Path(path)
    except (TypeError, ValueError):
        raise TransactionError("invalid_destination") from None
    # mkdir(parents=True) can otherwise create an unintended intermediate
    # directory even if the resolved leaf is outside a protected tree.
    _need(".." not in folder.parts, "invalid_destination")
    return folder


def _run(root, operation, fn):
    """Record failures in a recognized session, never log untrusted input."""
    try:
        if operation != "stage":
            _need(root.is_dir() and not root.is_symlink(), "missing_session")
            _need(core._read_record(root / "session.json") == _MARKER, "invalid_session")
        try:
            return fn()
        except (TransactionError, core.RevisionError) as exc:
            issue = str(exc)
        except OSError:
            issue = "storage_failure"
        except (ValueError, TypeError, RecursionError, KeyError, OverflowError):
            issue = "invalid_record"
        except Exception:
            issue = "operation_failed"
        record = {"operation": operation, "issue": issue, "time": core._now()}
        core._write_record(root / f"failure-{secrets.token_hex(16)}.json", record)
    except (TransactionError, core.RevisionError) as exc:
        issue = str(exc)
    except Exception:
        issue = "session_storage_failure"
    raise TransactionError(issue)


def _snapshot(bundle):
    _need(type(bundle) is dict and "fixture.json" in bundle and len(bundle) > 1, "package")
    frozen = {}
    used = {}
    for name, raw in bundle.items():
        _need(
            type(name) is str
            and name.isprintable()
            and (name == "fixture.json" or name.startswith("project/"))
            and type(raw) is bytes,
            "package",
        )
        # Avoid ambiguous files and directory aliases on case-insensitive hosts.
        segments = name.split("/")
        for n in range(1, len(segments) + 1):
            segment = "/".join(segments[:n])
            normalized = unicodedata.normalize("NFC", segment).casefold()
            entry = (segment, n == len(segments))
            _need(used.setdefault(normalized, entry) == entry, "ambiguous_artifact")
        frozen[name] = raw
    core._index(frozen)
    return frozen


def _json(value):
    if value is None or type(value) in (str, int, bool):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return all(_json(item) for item in value)
    return type(value) is dict and all(type(k) is str and _json(v) for k, v in value.items())


def _check(verify, original, candidate):
    left, right = original.copy(), candidate.copy()
    try:
        evidence = verify(left, right)
    except Exception:
        raise TransactionError("verification_failed") from None
    _need(left == original and right == candidate, "verifier_mutation")
    try:
        if type(evidence) is dict and type(evidence.get("eligible")) is bool and _json(evidence):
            return parse(canonical(evidence))
    except (ValueError, TypeError, OverflowError, RecursionError):
        pass
    raise TransactionError("invalid_evidence")


def _review(task, before, after, verify, protected):
    _need(type(task) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}", task), "task")
    original, candidate = _snapshot(before), _snapshot(after)
    _need(original.keys() == candidate.keys(), "file_set")
    proof = _check(verify, original, candidate)
    delta = sorted(k for k in original if original[k] != candidate[k])
    return core.Review(
        task=task,
        policy=POLICY,
        original=original,
        candidate=candidate,
        context={"evidence": proof},
        # These statuses refer solely to packaging and adapter eligibility.
        before={"status": "clean", "check": "package_shape"},
        after={"status": "clean" if proof["eligible"] else "issues", "check": "eligibility"},
        changes={
            "project_files": [k for k in delta if k.startswith("project/")],
            "fixture_changed": "fixture.json" in delta,
        },
        protected=protected,
    )


def stage(task, before, after, verify, run, *, ttl_seconds=900, protected=()):
    """Inspect once. An identical package gets only a non-actionable report."""
    root = _destination(run)
    guards = tuple(map(Path, protected))
    try:
        core._fresh(root, guards)
        root.mkdir(parents=True, exist_ok=False)
        core._write_record(root / "session.json", _MARKER)
    except core.RevisionError as exc:
        raise TransactionError(str(exc)) from None
    except (OSError, ValueError, RuntimeError):
        raise TransactionError("session_storage_failure") from None

    def prepare():
        _need(type(ttl_seconds) is int and 1 <= ttl_seconds <= 86400, "invalid_ttl")
        review = _review(task, before, after, verify, guards)
        evidence = review.context["evidence"]
        if review.original == review.candidate:
            report = {
                "task": task,
                "status": "retained" if evidence["eligible"] else "blocked",
                "approval_sha256": None,
                "expires": None,
                "blockers": [] if evidence["eligible"] else ["candidate_issues"],
                "package_sha256": digest(canonical(core._index(review.original))),
                "evidence": evidence,
                "changes": review.changes,
            }
            core._write_record(root / "report.json", report)
            return report
        result = core.stage(review, root / "review", ttl_seconds=ttl_seconds)
        return result | {"evidence": evidence, "changes": review.changes}

    return _run(root, "stage", prepare)


def _load(root, approval):
    _need(type(approval) is str and re.fullmatch("[0-9a-f]{64}", approval), "missing_approval")
    proposal, _ = core._load(root / "review", approval)
    _need(proposal.get("policy") == POLICY, "wrong_policy")
    return proposal


def decide(task, before, after, verify, run, out, *, action, approval, protected=()):
    """Explicitly approve or reject once, after rebinding live inputs and evidence."""
    root = _destination(run)

    def choose():
        _need(type(action) is str and action in ("approve", "reject"), "action")
        proposal = _load(root, approval)
        _need(proposal["task"] == task, "task_mismatch")
        _need(not (root / "review" / "decision.claim").exists(), "already_decided")
        guards = (root, *map(Path, protected))
        review = _review(task, before, after, verify, guards)
        # Rejection still needs the correct external fingerprint and fresh review.
        fresh = core._proposal(review, proposal["envelope"])
        _need(digest(canonical(fresh)) == approval, "stale_review")
        return core.decide(
            review,
            root / "review",
            _destination(out),
            approval=approval if action == "approve" else None,
        )

    return _run(root, "decide", choose)


def revert(run, out, *, approval, protected=()):
    """Copy back the complete original, once, only after successful adoption."""
    root = _destination(run)

    def restore():
        _load(root, approval)
        target = _destination(out)
        core._fresh(target, (root, *map(Path, protected)))
        return core.revert(root / "review", target, approval=approval)

    return _run(root, "revert", restore)
