"""Real board, real KiCad. Skipped only when KiCad 10 is absent."""

import json
import shutil
from pathlib import Path

import pytest

from copperloop.board import kicad
from copperloop.cli import SAMPLE, main

pytestmark = pytest.mark.skipif(
    not shutil.which("kicad-cli") or not kicad("version", cwd=Path.cwd()).startswith("10."),
    reason="KiCad CLI 10 is not installed",
)


@pytest.mark.parametrize(
    "args,status",
    [
        ([], 0),
        (["--layer", "B.Cu"], 0),
        (["--clearance", "0.65"], 1),
    ],
)
def test_demo(tmp_path, args, status):
    original = SAMPLE.read_bytes()
    assert main(["demo", "--out", str(tmp_path), *args]) == status
    assert SAMPLE.read_bytes() == original
    (folder,) = tmp_path.iterdir()
    result = json.loads((folder / "result.json").read_text())
    assert not result["before"]["passed"]
    assert result["before"]["checks"]["drc_clean"]
    assert result["after"]["checks"]["drc_clean"]
    assert result["after"]["passed"] == (status == 0)
    assert result["after"]["checks"]["minimum_coverage"] == (status == 0)
    html = (folder / "report.html").read_text()
    assert html.count("data:image/svg+xml;base64,") == 2
    assert "apply_zone" in html and "Scripted planner" in html


@pytest.mark.parametrize(
    "options,expected_layers,passed",
    [
        ("--layer auto --min-coverage 90", ["F.Cu", "B.Cu"], True),
        ("--layer auto --min-coverage 90 --max-attempts 1", ["F.Cu"], False),
        ("--layer F.Cu --min-coverage 90", ["F.Cu"], False),
        ("--layer auto --min-coverage 100", ["F.Cu", "B.Cu"], False),
        ("--layer auto --min-coverage 80", ["F.Cu"], True),
        ("--clearance 0.65 --allow-clearance 0.3", ["F.Cu", "F.Cu"], True),
        (
            "--layer auto --allow-clearance 0.65 --min-coverage 100 --max-attempts 4",
            ["F.Cu", "B.Cu", "F.Cu", "B.Cu"],
            False,
        ),
    ],
)
def test_feedback_loop(tmp_path, options, expected_layers, passed):
    before = SAMPLE.read_bytes()
    assert main(["demo", "--out", str(tmp_path), *options.split()]) == (0 if passed else 1)
    (folder,) = tmp_path.iterdir()
    out = json.loads((folder / "result.json").read_text())
    assert SAMPLE.read_bytes() == before
    assert [r["plan"]["layer"] for r in out["attempts"]] == expected_layers
    assert out["usage"]["tool_calls"] == 1 + 2 * len(expected_layers)
    assert out["usage"]["input_tokens"] is None
    assert out["after"]["passed"] == passed
    assert out["attempts"][-1]["attempts_remaining"] == 0
    for i, record in enumerate(out["attempts"], 1):
        trial = folder / "attempts" / f"{i:02d}"
        assert json.loads((trial / "grade.json").read_text()) == record
        assert json.loads((trial / "approved.json").read_text()) == record["plan"]
        assert record["grade"]["checks"]["routing_preserved"]
        assert record["grade"]["checks"]["one_target_zone"]
        if i < len(expected_layers):
            assert "minimum_coverage" in record["failed_checks"]
    assert (folder / "after.kicad_pcb").read_bytes() == (trial / "after.kicad_pcb").read_bytes()
    html = (folder / "report.html").read_text()
    assert html.count("data:image/svg+xml;base64,") == 1 + len(expected_layers)
