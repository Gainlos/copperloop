import json
import shutil
from pathlib import Path

import pytest
from sexpdata import dumps

from copperloop.board import child, read_board
from copperloop.evaluation.board import bend_count, evaluate, submit, thermostat
from copperloop.real.sources import DEFAULT_CACHE


def test_count_bends():
    assert bend_count([[0, 0], [0, 1], [0, 2], [1, 3]]) == 1


@pytest.mark.skipif(
    not shutil.which("kicad-cli") or not (DEFAULT_CACHE / "thermo").is_dir(),
    reason="requires KiCad and pinned E14",
)
def test_e14_admission_and_protection(tmp_path):
    board = thermostat(tmp_path / "setup", DEFAULT_CACHE)
    evidence = json.loads(Path("docs/evaluation/e14.json").read_bytes())
    start = evaluate(board, board.start, tmp_path / "noop")
    assert start == evidence["failed_start"]
    assert start["outcome"] == "projection" and all(start["checks"].values())
    witness = evidence["passing_witness"]
    assert submit(board, witness["points"][1:-1], tmp_path / "test") == witness
    assert witness["passed"] and witness["metrics"]["gap_mm"] <= 1
    assert submit(board, [[99, 99]], tmp_path / "outside")["outcome"] == "invalid"
    pcb = read_board(board.start)
    child(pcb, "general").append("changed")
    candidate = tmp_path / "edit.kicad_pcb"
    candidate.write_text(dumps(pcb))
    with pytest.raises(ValueError, match="Protected"):
        evaluate(board, candidate, tmp_path / "tampered")
