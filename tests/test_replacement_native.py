import shutil
from pathlib import Path

import pytest

from copperloop.replacement import assembly, audit, grade, study

ROOT = Path("/usr/share/kicad/demos")
pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli") and ROOT.is_dir()),
    reason="requires KiCad demo boards and ngspice",
)


def test_native_three_lot_witness_and_changed_land(tmp_path):
    choices = study.controls()["joint"]
    assembly.write(tmp_path, choices)
    prepared = grade.prepare(ROOT, tmp_path / "original")
    out = tmp_path / "evidence"
    result = grade.evaluate(ROOT, tmp_path, out, prepared=prepared)
    assert result["passed"] and result["measurements"] == 57
    record = audit.intake(tmp_path, "joint", choices, prepared)
    assert audit.replay("joint", choices, record)["passed"]
    board = next((out / "L02").glob("*.kicad_pcb"))
    text = board.read_text()
    point = text.index('"D910"')
    offset = text.index("(at 1 0)", point)
    board.write_text(text[:offset] + text[offset:].replace("(at 1 0)", "(at 1.1 0)", 1))
    with pytest.raises(ValueError, match="working_assembly_changed"):
        grade.inspect("L02", prepared, out / "L02", replay=True)


def test_native_one_backward_diode_does_not_block_others(tmp_path):
    choices = study.controls()["backwards"]
    assembly.write(tmp_path, choices)
    report = grade.evaluate(ROOT, tmp_path, tmp_path / "evidence")
    assert report["passed"] is False
    assert report["measurements"] == 57 and report["failed"] == ["L02/on", "L02/polarity"]
