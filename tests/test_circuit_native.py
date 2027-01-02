"""The Linux physical job requires both native tools and fails on any skip."""

import json
import shutil
from hashlib import sha256

import pytest

from copperloop.board import refill
from copperloop.functional import analysis, calibration, controls, fixture, grade
from copperloop.functional.census import manifest
from copperloop.functional.spec import TASKS

pytestmark = pytest.mark.skipif(
    not (shutil.which("ngspice") and shutil.which("kicad-cli")),
    reason="requires KiCad 10.0.8 and ngspice 44.2 in the pinned physical job",
)


@pytest.fixture(scope="module")
def native():
    return grade.engines()


@pytest.mark.parametrize("task", TASKS.values(), ids=TASKS)
def test_native_two_distinct_witnesses_and_drc_clean_noop(task, native, tmp_path):
    board = tmp_path / "submission.kicad_pcb"
    witnesses = set()
    for arm in ("unchanged", "robust", "alternate"):
        choices = controls.propose(task, arm)
        board.write_bytes(fixture.render(task, choices))
        report = grade.grade(task, board, tmp_path / arm, versions=native)
        assert report["status"] == ("electrical_failure" if arm == "unchanged" else "pass")
        assert report["drc"] == dict(errors=0, opens=0, excluded=0, warnings={})
        expected = {
            (scene, corner, c.signal, c.us): float(val[0])
            for (scene, corner, c), val in analysis.predict(task, [choices]).items()
        }
        assert len(report["measurements"]) == len(expected)
        for p in report["measurements"]:
            key = p["scenario"], p["corner"], p["signal"], p["us"]
            assert abs(p["value"] - expected.pop(key)) <= calibration.ABSOLUTE_ERROR[p["signal"]]
        if report["passed"]:
            witnesses.add(report["submitted_sha256"])
    assert len(witnesses) == 2


def test_native_nominal_only_false_accept_and_reaudit(tmp_path, native):
    task = TASKS["F03"]
    choices = {"R1": "22k", "C1": "15n"}
    case = next(c for c in manifest() if c["task"] == task.key and c["choices"] == choices)
    source = tmp_path / "candidate.kicad_pcb"
    source.write_bytes(fixture.render(task, choices))
    out = tmp_path / "native"
    result = grade.grade(task, source, out, versions=native)
    assert result["nominal_passed"] and result["status"] == "electrical_failure"
    assert calibration._native(out, case)["status"] == "measured"
    report = out / "grade.json"
    actual = json.loads(report.read_bytes())
    actual["passed"] = True
    report.write_text(json.dumps(actual))
    with pytest.raises(ValueError, match="grade_mismatch"):
        calibration._native(out, case)
    log = out / "simulation.log"
    log.write_text("fake")
    with pytest.raises(ValueError, match="artifact_digest"):
        calibration._native(out, case)


def test_native_open_and_structural_tamper(tmp_path, native):
    task = TASKS["F01"]
    source = tmp_path / "candidate.kicad_pcb"
    original = fixture.render(task, controls.propose(task, "robust"))
    damaged = b"\n".join(x for x in original.split(b"\n") if not x.startswith(b"  (segment"))
    source.write_bytes(damaged)
    rejected = grade.grade(task, source, tmp_path / "tamper", versions=native)
    assert rejected["status"] == "invalid_artifact"
    assert rejected["reason"] == "protected_content"
    assert not rejected["measurements"]
    # Independently establish the control really is a disconnected KiCad PCB.
    assert refill(source)["unconnected_items"]


def test_native_freshly_extracted_board_cannot_be_swapped(tmp_path, native):
    task = TASKS["F02"]
    source = tmp_path / "candidate.kicad_pcb"
    source.write_bytes(fixture.render(task))
    out = tmp_path / "native"
    grade.grade(task, source, out, versions=native)
    case = next(c for c in manifest() if c["task"] == task.key and c["choices"] == task.initial)
    saved = out / "submission.kicad_pcb"
    altered = saved.read_bytes().replace(b'"10n"', b'"100n"')
    assert altered != saved.read_bytes()
    saved.write_bytes(altered)
    path = out / "grade.json"
    report = json.loads(path.read_bytes())
    report["artifacts"][saved.name] = sha256(altered).hexdigest()
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="round-trip"):
        calibration._native(out, case)
