"""The physical CI job includes the original local project libraries and demo pairs."""

import json
import shutil
from pathlib import Path

import pytest

from copperloop.receivers import audit, cohort, grade, solver
from copperloop.receivers.spec import BOARDS

ROOT = Path("/usr/share/kicad/demos")
pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli") and ROOT.is_dir()),
    reason="requires original KiCad demo projects in the pinned image",
)


@pytest.mark.parametrize(
    ("key", "arm"),
    [
        ("N03", "joint"),
        ("N04", "joint"),
        ("N05", "joint"),
        ("N04", "fault_current"),
        ("N05", "fault_part_variety"),
    ],
)
def test_real_project_warning_preservation_and_independent_gates(key, arm, tmp_path):
    bench = BOARDS[key]
    choices = solver.solve(bench, arm) if arm == "joint" else cohort.counterexample(bench, arm[6:])
    case = dict(task=key, arm=arm, choices=choices)
    change = tmp_path / "changes.json"
    change.write_text(json.dumps(choices))
    report = grade.evaluate(bench, ROOT, change, tmp_path / "evidence")
    assert report["passed"] is (arm == "joint")
    assert report["physical"]["clean_delta"]
    assert report["physical"]["warning_signature"] == report["baseline"]["warning_signature"]
    assert report["physical"]["protected"] == report["baseline"]["protected"]
    raw = audit._intake(tmp_path, bench, case)
    checked = audit._result(bench, case, raw)
    assert audit._match(checked) and not checked["disagreements"]
    assert checked["probes"] == (54 if key == "N03" else 520)
