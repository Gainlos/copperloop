"""Real positive, negative and tamper controls require the pinned Linux tools."""

import shutil
import sys
from pathlib import Path

import pytest

from copperloop.chord import build, decoder, matrix, physical, spice, verdict
from copperloop.revision import core

pytestmark = pytest.mark.skipif(
    not (sys.platform == "linux" and shutil.which("kicad-cli") and shutil.which("ngspice")),
    reason="pinned Linux worker",
)


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("01-single", "pass"),
        ("01-bare", "collision"),
        ("open", "diagnostics"),
        ("bom", "project_profile"),
        ("decoder", "decoder_failure"),
    ],
)
def test_native_chord_measurement(case, expected, tmp_path):
    cfg = core._read_record(
        Path(__file__).resolve().parents[1] / "docs/evaluation/v69/protocol.json"
    )
    assert cfg["version"] == "chord-1"
    pair = (0, 1)
    actions = matrix.actions(pair)
    files = build.project(*build.design(pair, "bare" if case == "01-bare" else "single"), actions)
    if case == "open":
        pcb = files["chord.kicad_pcb"].splitlines(keepends=True)
        del pcb[next(i for i, k in enumerate(pcb) if k.startswith(b"(segment"))]
        files["chord.kicad_pcb"] = b"".join(pcb)
    if case == "bom":
        files["bom.csv"] = files["bom.csv"].replace(b"SIGNAL_DIODE", b"wrong")
    if case == "decoder":
        files[decoder.FILE] = decoder.emit([decoder.INVALID] * 512)
    board = physical.inspect(files, tmp_path / "board")
    if "issue" in board:
        assert board["issue"] == expected
        return
    assert len(board["geometry"]["groups"]) in (6, 7)
    record = spice.measure(board["slots"], board["diodes"], actions)
    assert spice.audit(board["slots"], board["diodes"], actions, record)
    assert verdict.grade(actions, decoder.read(files[decoder.FILE]), record)["status"] == expected
