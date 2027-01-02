"""T00 routing-only proposal. All diagnostics use public preflight checks."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind import kit
from ..blind.workorder import DEV, parse
from ..design.contract import MAX_BYTES
from ..workbench import checks
from .core import Review, RevisionError


def review(delivery: Path, design: Path, *, kit_dir: Path | None = None):
    original, public_sha = checks._snapshot(delivery, kit_dir)
    candidate = kit.artifacts(DEV["id"], checks._read(design, MAX_BYTES))
    first, next_ = (parse(files["design.json"]) for files in (original, candidate))
    protected_changes = [key for key in ("netlist", "bom", "place") if first[key] != next_[key]]
    blockers = ["changed_" + key for key in protected_changes]
    if original[kit.PCB] == candidate[kit.PCB]:
        blockers.append("no_board_change")
    with TemporaryDirectory(prefix="t00-review-") as tmp:
        reports = []
        for name, files in (("draft", original), ("revision", candidate)):
            project = Path(tmp) / name
            kit.write(project, files)
            reports.append(
                checks.preflight(project, Path(tmp) / (name + "-check"), kit_dir=kit_dir)
            )
    if (
        checks._snapshot(delivery, kit_dir) != (original, public_sha)
        or checks._read(design, MAX_BYTES) != candidate["design.json"]
    ):
        raise RevisionError("inputs_changed_during_check")
    before, after = reports
    if before["status"] == "clean":
        blockers.append("clean_draft")
    if before["binding"]["kicad_version"] != after["binding"]["kicad_version"]:
        blockers.append("tool_version_changed")
    protected = [delivery]
    if kit_dir is not None:
        protected.append(kit_dir)
    if design.name == "design.json" and all((design.parent / name).exists() for name in kit.FILES):
        protected.append(design.parent)
    return Review(
        task=DEV["id"],
        policy="t00-repair-tracks-1",
        original=original,
        candidate=candidate,
        context=dict(public_kit_sha256=public_sha, external_kit=kit_dir is not None),
        before=before,
        after=after,
        changes=dict(
            protected_changes=protected_changes,
            original_tracks=first["tracks"],
            candidate_tracks=next_["tracks"],
        ),
        blockers=tuple(blockers),
        protected=tuple(protected),
    )
