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
    assert result["after"]["checks"]["filled_at_least_80_percent"] == (status == 0)
    html = (folder / "report.html").read_text()
    assert html.count("data:image/svg+xml;base64,") == 2
    assert "apply_zone" in html and "Scripted planner" in html
