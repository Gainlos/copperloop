"""Check public-board edits without downloading a PCB or asking a model."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError
from sexpdata import dumps, loads

from copperloop.board import child, children, kicad, read_board
from copperloop.cli import main
from copperloop.real import sources
from copperloop.real.dataset import EditTask, RealCase, ViaGuard, load_real
from copperloop.real.edit import Edit, edit_board, planes, select
from copperloop.real.grading import grade_edit, measure_edit

CLEAN = {"violations": [], "unconnected_items": []}
FULL = (1, 1, 11, 11)
WINDOW = (3, 3, 7, 7)
F = "F.Cu"
B = "B.Cu"


def face(side, bounds):
    x, y, u, v = bounds
    return loads(
        f'(filled_polygon (layer "{side}") (pts (xy {x} {y})(xy {u} {y})(xy {u} {v})(xy {x} {v})))'
    )


def task(action, *, guard=None):
    plan = Edit(
        action=action,
        net="GND",
        layer=F,
        clearance_mm=0.5 if action == "cutout" else 0.3,
        region=None if action == "clearance" else WINDOW,
    )
    return EditTask(
        plans=(plan,), anchor=(4, 4) if action == "local" else None, guard=guard, min_coverage=70
    )


def board_pair(bare, t):
    root = read_board(bare)
    root.append(loads('(via (at 4 4) (size 0.8) (net "GND") (layers "F.Cu" "B.Cu"))'))
    root.append(loads('(via (at 7.6 5) (size 0.8) (net "RST") (layers "F.Cu" "B.Cu"))'))
    root.append(
        loads('(zone (uuid "other") (net "+3V3") (layer "In1.Cu") (connect_pads (clearance 0.5)))')
    )
    p = t.plans[0]
    if p.action != "local":
        root.append(
            loads("""(zone (uuid "plane") (net "GND") (layers "F.Cu" "B.Cu")
          (min_thickness 0.25) (connect_pads (clearance 0.5))
          (polygon (pts (xy 1 1)(xy 11 1)(xy 11 11)(xy 1 11))))""")
        )
        root[-1].extend(face(side, FULL) for side in (F, B))
    bare.write_text(dumps(root))
    bare.with_suffix(".kicad_pro").write_text("settings")
    after = bare.with_name("after.kicad_pcb")
    edit_board(bare, after, p)
    assert after.with_suffix(".kicad_pro").read_text() == "settings"
    candidate = read_board(after)
    zone = select(candidate, p)
    for part in children(zone, "filled_polygon"):
        zone.remove(part)

    def grade(drc=CLEAN):
        after.write_text(dumps(candidate))
        return grade_edit(bare, after, p, t, drc)

    return grade, zone, candidate


def test_fetch_is_explicit_cached_pinned_and_fail_closed(monkeypatch, tmp_path):
    for project in (sources.SOURCES | sources.PLACEMENT_SOURCES).values():
        assert re.fullmatch("[0-9a-f]{40}", project["commit"])
        assert "LICENSE" in project["files"] and project["license"] == "MIT"
        assert all(re.fullmatch("[0-9a-f]{64}", s) for s in project["files"].values())
    data = b"board"
    entry = {
        "repo": "example/test",
        "commit": "f" * 40,
        "files": {"dir/a.kicad_pcb": hashlib.sha256(data).hexdigest()},
    }
    monkeypatch.setattr(sources, "SOURCES", {"test": entry})
    monkeypatch.setattr(sources, "PLACEMENT_SOURCES", {})
    calls = []
    monkeypatch.setattr(sources, "get_bytes", lambda url: calls.append(url) or data)
    with pytest.raises(ValueError, match="bench fetch"):
        sources.read_source("test", tmp_path)
    assert not calls
    assert main(["bench", "fetch", "--cache", str(tmp_path)]) == 0
    assert sources.read_source("test", tmp_path) == {".kicad_pcb": data}
    assert len(calls) == 1 and entry["commit"] in calls[0]
    next(tmp_path.rglob("*.kicad_pcb")).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Checksum"):
        sources.read_source("test", tmp_path, fetch=True)
    assert len(calls) == 1
    monkeypatch.setattr(sources, "get_bytes", lambda url: b"wrong")
    with pytest.raises(ValueError, match="Checksum"):
        sources.read_source("test", tmp_path / "other", fetch=True)
    assert not (tmp_path / "other").exists()


def test_suite_does_not_pass_labels_to_the_planner(capsys):
    assert main(["bench", "list", "--suite", "real", "--case", "rz-10"]) == 0
    assert "real-zones-v1 · 1 cases" in capsys.readouterr().out
    assert main(["bench", "list", "--suite", "real", "--case", "cl-01"]) == 2
    data = load_real()
    assert {c.layout for c in data.cases} == sources.SOURCES.keys()
    for case in data.cases:
        t = case.task()
        assert not {"control", "solutions", "repair", "layout", "id"}.intersection(t.model_dump())
        assert t.plans == case.task(single=True).plans
        attempts = [{"plan": t.plans[0].model_dump(mode="json"), "grade": {"passed": False}}]
        assert t.plans[0] not in t.remaining(attempts)
        with pytest.raises(ValueError, match="budget"):
            t.validate_preview(t.plans[0], attempts)


@pytest.mark.parametrize(
    "change",
    [
        {"region": [1, 1, 0, 2]},
        {"anchor": None},
        {"anchor": [0, 0]},
        {"clearances": [0.2, 0.2]},
        {"solutions": [0]},
        {"guard": {"net": "GND", "at": [4, 4], "gap_mm": 0.1}},
    ],
)
def test_invalid_objective(change):
    case = load_real().select(["rz-08"])[0]
    with pytest.raises(ValidationError):
        RealCase.model_validate_json(json.dumps({**case.model_dump(), **change}))


@pytest.mark.parametrize("operation", ["local", "cutout", "clearance"])
def test_no_op_and_unauthorized_edits_never_score(bare, operation):
    t = task(operation)
    board_pair(bare, t)
    plan = t.plans[0]
    grade = grade_edit(bare, bare, plan, t, CLEAN)
    assert grade["score"] == 0 and not grade["passed"]
    with pytest.raises(ValueError, match="outside"):
        measure_edit(bare, bare, plan.model_copy(update={"net": "+3V3"}), t)


def test_clearance_must_change_real_fill_on_a_preserved_plane(bare):
    grade, z, root = board_pair(bare, task("clearance"))
    z.extend([face(F, FULL), face(B, FULL)])
    assert not grade()["checks"]["locality"]
    z[-1] = face(B, (1, 1, 7, 11))
    result = grade()
    assert result["per_layer_pct"] == {F: 100, B: 60}
    assert not result["passed"] and result["score"] == 42.86
    z[-1] = face(B, (1, 1, 9, 11))
    assert grade()["passed"]
    child(z, "uuid")[1] = "replacement"
    assert grade()["score"] == 0
    child(z, "uuid")[1] = "plane"
    child(planes(root)["other"], "net")[1] = "changed"
    assert not grade()["checks"]["zones_preserved"]


def test_cutout_requires_an_empty_window_on_both_sides_and_no_other_loss(bare):
    grade, z, _ = board_pair(bare, task("cutout"))
    strips = [(1, 1, 11, 3), (1, 7, 11, 11), (1, 3, 3, 7), (7, 3, 11, 7)]
    z.extend(face(side, r) for side in (F, B) for r in strips)
    assert grade()["passed"]
    assert grade({**CLEAN, "unconnected_items": [{}]})["score"] == 0
    z.append(face(B, WINDOW))
    assert grade()["per_layer_pct"] == {F: 100, B: 0}
    assert not grade()["passed"]
    z.pop()
    z.pop()
    assert not grade()["checks"]["locality"]


def test_local_requires_real_via_contact_and_no_spill_or_component_changes(bare):
    grade, z, root = board_pair(bare, task("local"))
    z.append(face(F, WINDOW))
    assert grade()["passed"]
    z[-1] = face(F, (4.1, 3, 7, 7))
    result = grade()
    assert (
        result["coverage_pct"] > 70
        and not result["checks"]["anchor_connected"]
        and result["score"] == 0
    )
    z[-1] = face(F, (3, 3, 8, 7))
    assert grade()["outside_mm2"] == 4 and not grade()["passed"]
    z[-1] = face(F, WINDOW)
    z.append(face(B, WINDOW))
    assert not grade()["checks"]["zones_preserved"]
    z.pop()
    child(root, "footprint")[1] = "replaced"
    assert not grade()["checks"]["board_preserved"] and grade()["score"] == 0


def test_via_guard_uses_actual_gap_from_edge_not_nominal_clearance(bare):
    guard = ViaGuard(net="RST", at=(7.6, 5), gap_mm=0.3)
    grade, z, _ = board_pair(bare, task("local", guard=guard))
    z.append(face(F, WINDOW))
    result = grade()
    assert result["coverage_pct"] == 100 and result["via_gap_mm"] == 0.2
    assert not result["checks"]["via_gap"] and result["score"] == 0
    z[-1] = face(F, (3, 3, 6.8, 7))
    assert grade()["via_gap_mm"] == 0.4 and grade()["passed"]


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not kicad("version", cwd=Path.cwd()).startswith("10.")
    or not (sources.DEFAULT_CACHE / "stm32" / sources.SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad 10 and a previously fetched STM32 project",
)
def test_real_repair_and_negative_control_replay(tmp_path):
    original = sources.read_source("stm32", sources.DEFAULT_CACHE)
    assert (
        main(
            [
                "bench",
                "run",
                "--suite",
                "real",
                "--case",
                "rz-10",
                "--case",
                "rz-11",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    (root,) = tmp_path.iterdir()
    repaired = json.loads((root / "rz-10/result.json").read_bytes())
    assert repaired["before"]["unconnected"] == 1
    assert repaired["after"]["unconnected"] == 0 and repaired["after"]["passed"]
    assert len(repaired["attempts"]) == 2
    assert "dashed outline" in (root / "rz-10/report.html").read_text()
    rejected = json.loads((root / "rz-11/result.json").read_bytes())["after"]
    assert (
        rejected["coverage_pct"] == 100 and rejected["score"] == 0 and rejected["unconnected"] == 1
    )
    assert json.loads((root / "summary.json").read_bytes())["metrics"]["exhausted"] == 1
    assert sources.read_source("stm32", sources.DEFAULT_CACHE) == original
