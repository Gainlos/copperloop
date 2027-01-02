"""Native extension controls using original pinned board and schematic pairs."""

import json
import shutil
from pathlib import Path

import pytest
from sexpdata import dumps

from copperloop.board import child, children, read_board
from copperloop.corpus.networks import native
from copperloop.indicator import audit, grade, layout, physical, render, runner, study
from copperloop.indicator.spec import ORDERS

ROOT = Path("/usr/share/kicad/demos")
pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli") and ROOT.is_dir()),
    reason="requires native indicator verification",
)


@pytest.mark.parametrize(
    "key,arm",
    [
        ("L01", "joint"),
        ("L02", "alternate"),
        ("L03", "joint"),
        ("L01", "reverse"),
        ("L01", "crossed"),
        ("L01", "open"),
    ],
)
def test_public_project_to_verified_patch(key, arm, tmp_path):
    order = ORDERS[key]
    pub = tmp_path / "public"
    runner.export(order, ROOT, pub)
    public = json.loads((pub / "requirements.json").read_bytes())
    data = study.proposals(order, layout.scene(pub / public["pcb"]))[0][arm]
    prepared = physical.start(order, ROOT, tmp_path / "pristine")
    path = tmp_path / "patch.json"
    path.write_text(json.dumps(data))
    result = grade.evaluate(order, ROOT, path, tmp_path / "evidence", prepared=prepared)
    raw = audit._intake(tmp_path, order, data, *prepared[1:])
    row = audit.score(order, arm, raw)
    assert audit.matches(arm, row) and result["status"] == row["status"]
    assert bool(raw["values"]) == (arm not in ("crossed", "open"))
    if arm == "joint":
        (tmp_path / "evidence/branch.log").write_text("changed")
        with pytest.raises(ValueError, match="files"):
            audit._intake(tmp_path, order, data, *prepared[1:])


@pytest.mark.parametrize("tamper", ["normalized_segment", "net", "schematic", "unrelated"])
def test_existing_project_cannot_be_edited(tamper, tmp_path):
    order = ORDERS["L01"]
    board, original, snapshot = physical.start(order, ROOT, tmp_path / "project")
    data = study.proposals(order, snapshot)[0]["joint"]
    render.apply(order, board, data)
    if tamper == "schematic":
        sheet = board.with_suffix(".kicad_sch")
        raw = sheet.read_text()
        old = '"' + data["resistor"] + '"'
        at = raw.rindex(old)
        sheet.write_text(raw[:at] + '"2.2k"' + raw[at + len(old) :])
    else:
        root = read_board(board)
        segment = children(root, "segment")[0]
        if tamper == "net":
            pad = next(
                p
                for fp in children(root, "footprint")
                for p in children(fp, "pad")
                if children(p, "net") and child(p, "net")[1] == "VCC"
            )
            child(pad, "net")[1] = "GND"
        elif tamper == "normalized_segment":
            uid = child(segment, "uuid")[1]
            assert child(segment, "net")[1] == "VCC"
            child(segment, "net")[1] = "GND"
        else:
            child(segment, "width")[1] += 0.01
        board.write_text(dumps(root))
    native(board, match_by_pins=True)
    gates = physical.inspect(order, board, original, snapshot, data)["gates"]
    if tamper == "normalized_segment":
        saved = next(
            t for t in children(read_board(board), "segment") if child(t, "uuid")[1] == uid
        )
        assert child(saved, "net")[1] == "VCC" and all(gates.values())
        return
    assert not gates["terminals" if tamper == "schematic" else "protected"]
