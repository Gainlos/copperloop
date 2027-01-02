"""One candidate from public evidence, followed by one fresh participant recheck."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint, kit, patch, review
from ..revision.core import _fresh, _write_record, _write_snapshot
from . import copper, delta, indicator, power
from .edit import Edit

PROTOCOL = "copperloop-local-repair-1"


def contract():
    root = Path(__file__).resolve().parents[1]
    dependencies = [
        "engineering/review.py",
        "engineering/rail.py",
        "engineering/led.py",
        "engineering/writer.py",
        "revision/core.py",
        "replacement/assembly.py",
        "expansion/physical.py",
        "design/physical.py",
        "design/contract.py",
        "design/render.py",
        "assembly/schematic.py",
        "assembly/verify.py",
        "blind/workorder.py",
        "board.py",
    ]
    files = [root / name for name in dependencies] + sorted((root / "repair").glob("*.py"))
    return dict(
        protocol=PROTOCOL,
        sources={p.relative_to(root).as_posix(): digest(p.read_bytes()) for p in files},
        candidate_limit=1,
        approval="required_separately",
        power=dict(
            tap="fixed",
            placement="fixed",
            editable_parts=list(power.PARTS),
            steps=list(power.STEPS),
            reserve=power.MIN_MARGIN,
            order=["changed_parts", "descending_reserve", "unit_cents", "labels"],
        ),
        copper=dict(
            opens=1,
            maximum_new_bends=1,
            max_segments=copper.MAX_SEGMENTS,
            max_patch_mm=copper.MAX_MM,
            clearance_mm=copper.CLEARANCE,
            order=["length", "segments", "layer", "coordinates"],
        ),
        indicator=dict(
            scope="diagnosed_lots_only",
            order=["lots", "fields", "sku_changes", "rotation", "cost", "lot_order"],
        ),
    )


def plan(folder: Path, draft: Path):
    """Return (deterministic report, submission files or None) without writing to inputs."""
    key, initial, req = kit(folder)
    source = patch(key, draft, initial)
    # Use the public review as a read-only diagnostic on the identical first draft.
    first = review(folder, draft, draft)
    if first.before != first.after or first.original != first.candidate:
        raise ValueError("unstable_draft")
    before = first.before
    if before["status"] == "clean":
        edit = Edit("inspect", "clean_draft")
    elif key == "P01":
        edit = power.revise(req, source, before)
    elif key == "K01":
        edit = indicator.revise(folder, source, before)
    else:
        raise ValueError("unsupported_order")

    after = None
    checked_project_sha = None
    candidate = edit.candidate
    attempt = fingerprint(candidate) if candidate else None
    status = "unchanged" if before["status"] == "clean" else "manual"
    if candidate is not None:
        if candidate == source or candidate.keys() != source.keys():
            raise ValueError("invalid_candidate")
        with TemporaryDirectory(prefix="repair-public-") as tmp:
            location = Path(tmp) / "candidate"
            _write_snapshot(location, candidate)
            final = review(folder, draft, location)
        if (
            final.original != first.original
            or final.before != before
            or final.context != first.context
            or any(final.candidate[name] != data for name, data in candidate.items())
        ):
            raise ValueError("review_drift")
        after = final.after
        delta.verify(source, candidate, before, after, edit)
        checked_project_sha = fingerprint(final.candidate)
        if not final.blockers and after["status"] == "clean":
            status = "proposed"
        else:
            edit.reason = "candidate_recheck_failed"
            candidate = None
    if kit(folder)[1] != initial or patch(key, draft, initial) != source:
        raise ValueError("inputs_changed_during_repair")
    report = dict(
        protocol=PROTOCOL,
        contract_sha256=digest(canonical(contract())),
        task=key,
        status=status,
        method=edit.method,
        reason=edit.reason,
        issues=before["issues"],
        kit_sha256=fingerprint(initial),
        draft_sha256=fingerprint(source),
        draft_project_sha256=fingerprint(first.original),
        attempt_sha256=attempt,
        checked_project_sha256=checked_project_sha,
        diagnostic_context_sha256=digest(canonical(first.context)),
        candidate_sha256=attempt if candidate else None,
        changes=edit.changes,
        cost=edit.cost | dict(candidate_checks=int(attempt is not None)),
        before=before,
        after=after,
    )
    return report, candidate


def repair(folder: Path, draft: Path, out: Path):
    """Materialize a proposal for the existing engineering review and approval commands."""
    _fresh(out, (folder, draft))
    report, candidate = plan(folder, draft)
    out.mkdir(parents=True, exist_ok=False)
    if candidate is not None:
        _write_snapshot(out / "candidate", candidate)
    _write_record(out / "report.json", report)
    return report
