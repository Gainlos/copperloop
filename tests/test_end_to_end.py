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


def test_ambiguous_pair_and_exhaustive_labels(tmp_path):
    from copperloop.benchmark.dataset import load
    from copperloop.board import inspect_board

    a, b = load().select(["cl-17", "cl-18"])
    assert main(["bench", "verify", "--out", str(tmp_path), "--case", a.id, "--case", b.id]) == 0
    (root,) = tmp_path.iterdir()
    assert inspect_board(root / a.id / "before.kicad_pcb") == inspect_board(
        root / b.id / "before.kicad_pcb"
    )
    result = json.loads((root / "verification.json").read_text())
    assert result["plan_count"] == 12
    assert [[p["layer"] for p in c["plans"] if p["passed"]] for c in result["cases"]] == [
        ["F.Cu"],
        ["B.Cu"],
    ]


def test_batch_reuses_agent_and_writes_reports(tmp_path):
    assert main(["bench", "run", "--out", str(tmp_path), "--case", "cl-13", "--case", "cl-06"]) == 0
    (root,) = tmp_path.iterdir()
    summary = json.loads((root / "summary.json").read_text())
    metrics = summary["metrics"]
    assert metrics["tasks"] == metrics["passed"] == metrics["exhausted"] == 1
    assert metrics["mean_score"] == 90
    assert metrics["recovery_pct"] == 100
    for case in summary["cases"]:
        result = json.loads((root / case["id"] / "result.json").read_text())
        assert result["after"]["score"] == case["score"]
        trace = (root / case["id"] / "trace.json").read_text()
        assert "solution_indices" not in trace and "score" in trace
        assert f"{case['id']}/report.html" in (root / "index.html").read_text()
        assert "Score out of 100" in (root / case["id"] / "report.html").read_text()
