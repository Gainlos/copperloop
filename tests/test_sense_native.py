"""Paired real board checks. Original assets stay inside the KiCad image."""

import json
import shutil
from pathlib import Path

import pytest

from copperloop.functional.grade import engines
from copperloop.sense import artifact, audit, grade, validation
from copperloop.sense.brief import SOURCE, TASKS

ROOT = Path("/usr/share/kicad/demos")
pytestmark = pytest.mark.skipif(
    not (
        shutil.which("ngspice") and shutil.which("kicad-cli") and (ROOT / SOURCE["board"]).is_file()
    ),
    reason="requires bundled KiCad demos and ngspice in the pinned physical job",
)


@pytest.fixture(scope="module")
def baseline():
    return grade.reference(TASKS["N01"], ROOT), engines()


@pytest.mark.parametrize(
    ("key", "arm", "passed"),
    [
        ("N01", "unchanged", False),
        ("N01", "robust", True),
        ("N02", "robust", True),
        ("N02", "opposite", False),
    ],
)
def test_real_terminal_extraction_and_cross_brief_controls(tmp_path, baseline, key, arm, passed):
    task = TASKS[key]
    original, versions = baseline
    choices = validation.control(task, arm)
    source = tmp_path / "changes.json"
    source.write_text(json.dumps(choices))
    out = tmp_path / "evidence"
    result = grade.evaluate(task, ROOT, source, out, baseline=original, versions=versions)
    assert result["status"] == ("pass" if passed else "electrical_failure")
    assert result["protected_after"] == original and not any(result["physical"].values())
    assert len(result["measurements"]) == 54
    case = dict(task=key, choices=choices)
    assert audit.raw(tmp_path, case, original)["status"] == "measured"
    pcb = out / "project" / "StickHub.kicad_pcb"
    text = pcb.read_text()
    assert 'property "Reference" "R3"' in text
    pcb.write_text(text.replace('property "Reference" "R3"', 'property "Reference" "R999"'))
    assert artifact.preserved_digest(task, pcb) != original
    with pytest.raises(ValueError, match="hashes"):
        audit.raw(tmp_path, case, original)


def test_project_identity_covers_schematic_drift(tmp_path):
    project = tmp_path / "source" / "stickhub"
    shutil.copytree(ROOT / "stickhub", project)
    p = project / "StickHub.kicad_sch"
    p.write_bytes(p.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="digest mismatch"):
        artifact.prepare(project.parent, tmp_path / "bad")
