"""Offline contract tests never invoke a simulator or a provider."""

import json
import subprocess

import pytest

from copperloop.cli import main
from copperloop.functional import analysis, calibration, controls, fixture, grade, spice
from copperloop.functional.census import manifest
from copperloop.functional.spec import TASKS, Check, corners


@pytest.mark.parametrize(
    ("key", "count", "nominal", "passing"),
    [("F01", 72, 2, 2), ("F02", 72, 7, 7), ("F03", 72, 12, 6), ("F04", 1296, 185, 165)],
)
def test_closed_form_and_controls(key, count, nominal, passing):
    task = TASKS[key]
    options = analysis.enumerate_options(task)
    assert len(options) == count
    m, r = analysis.margins(task, options)
    assert int((m >= 0).sum()) == nominal and int((r >= 0).sum()) == passing
    assert m[options.index(task.initial)] < 0
    assert len(list(corners(task))) == 2 ** len(task.parts) + 1
    strong = controls.propose(task, "robust")
    assert strong != controls.propose(task, "alternate")
    assert r[options.index(strong)] == max(r)
    assert m[options.index(controls.propose(task, "minimal"))] >= 0
    assert fixture.validate_bytes(task, fixture.render(task, strong)) == strong


def test_export_is_blind_and_private_files_do_not_participate(tmp_path, monkeypatch):
    dest = tmp_path / "public"
    assert main(["circuit", "export", "F01", "--out", str(dest)]) == 0
    assert {f.name for f in dest.iterdir()} == {
        "instruction.md",
        "submission.kicad_pcb",
        "requirements.json",
    }
    info = json.loads((dest / "requirements.json").read_text())
    assert "witness" not in str(info) and info["catalogue"]["1k"]["si"] == 1000
    assert main(["circuit", "export", "F01", "--out", str(dest)]) == 2
    path = dest / "submission.kicad_pcb"
    path.with_suffix(".kicad_pro").write_text("bad")
    path.with_suffix(".drc.json").write_text('{"violations":[]}')

    def native(board):
        assert not board.with_suffix(".kicad_pro").exists()
        assert not board.with_suffix(".drc.json").exists()
        return dict(violations=[], unconnected_items=[{}])

    monkeypatch.setattr(grade, "refill", native)
    monkeypatch.setattr(grade, "engines", lambda: calibration.TARGET)
    out = tmp_path / "results"
    assert main(["circuit", "grade", "F01", str(path), "--out", str(out)]) == 1
    report = json.loads((out / "grade.json").read_text())
    assert report["status"] == "physical_failure" and report["drc"]["opens"] == 1
    assert report["measurements"] == []


@pytest.mark.parametrize(
    "edit",
    [
        lambda b: b.replace(b"47k", b"47R"),
        lambda b: b.replace(b"47k", b"1e-99"),
        lambda b: b.replace(b"47k", b"100\n.end"),
        lambda b: b.replace(b"width 0.4", b"width 0.41"),
        lambda b: b.replace(b'(net 1 "GND")', b'(net 1 "OUT")'),
        lambda b: b.replace(b'R1"', b'R2"'),
        lambda b: b.replace(b"(segment", b"(via"),
        lambda b: b + b"\n",
        lambda b: b"\0" * (fixture.LIMIT + 1),
    ],
)
def test_no_unauthorized_edits_before_native_tools(edit, tmp_path, monkeypatch):
    task = TASKS["F01"]
    p = tmp_path / "board.kicad_pcb"
    p.write_bytes(edit(fixture.render(task)))
    monkeypatch.setattr(grade, "engines", lambda: pytest.fail())
    result = grade.grade(task, p, tmp_path / "out")
    assert result["status"] == "invalid_artifact" and result["passed"] is False
    assert not result["measurements"]


def test_linked_and_missing_inputs(tmp_path):
    task = TASKS["F02"]
    p = tmp_path / "board.kicad_pcb"
    with pytest.raises(fixture.InvalidArtifact):
        fixture.read_submission(task, p)
    q = p.with_suffix(".txt")
    q.write_bytes(fixture.render(task))
    p.symlink_to(q)
    with pytest.raises(fixture.InvalidArtifact):
        fixture.read_submission(task, p)


@pytest.mark.parametrize(
    "log",
    [
        "",
        "cl0 = NaN",
        "cl0 = 1e309",
        "cl0 = 1.2oops",
        "cl0 = 2\ncl0 = 2",
        "cl0 = 2\ncl1 = 1",
        "cl0 = 2\nWarning: interrupted",
        "cl0 = 2\nError: bad",
        "cl0 = 2\nTimestep too small",
    ],
)
def test_ngspice_missing_and_invalid_measurements_are_infrastructure_faults(log):
    with pytest.raises(spice.SimulatorError):
        spice.measurements(log, {"cl0": ("test", "nominal", Check("vout", 5, 1, 3))})


def test_supply_current_sign():
    p = {"cl0": ("test", "nominal", Check("isupply", 5, 0, 0.01))}
    assert spice.measurements("cl0 = -2.34e-04", p)[0][3] == 0.000234


@pytest.mark.parametrize("error", ["missing", "timeout", "nonzero"])
def test_failed_simulation_is_never_a_negative_measurement(monkeypatch, tmp_path, error):
    task = TASKS["F02"]
    p = tmp_path / "board.kicad_pcb"
    p.write_bytes(fixture.render(task))
    monkeypatch.setattr(spice.shutil, "which", lambda name: None if error == "missing" else "/test")

    def run(*args, **kwargs):
        assert kwargs["env"].keys() == {"HOME", "LC_ALL", "PATH"}
        if error == "timeout":
            raise subprocess.TimeoutExpired("test", 30)
        return subprocess.CompletedProcess([], 1)

    monkeypatch.setattr(spice.subprocess, "run", run)
    monkeypatch.setattr(grade, "kicad_version", lambda: "10.0.8")
    result = grade.grade(task, p, tmp_path / "out")
    assert result["status"] == "runtime_error" and result["passed"] is None
    assert result["measurements"] == []


def test_no_user_data_becomes_spice_commands():
    task = TASKS["F04"]
    data = {p.ref: (p.start, p.a, p.b) for p in task.parts}
    with pytest.raises(ValueError):
        spice.deck(task, {**data, "C1": ("100n\n.end", "MID", "GND")})
    with pytest.raises(spice.SimulatorError):
        spice.deck(task, {**data, "R2": ("100R", "MID", "VIN")})
    text, idx = spice.deck(task, data)
    assert len(idx) == 85 and text.count(".measure tran") == 85 and ".include" not in text


def test_inclusive_limits_reject_duplicate_incomplete_and_nonfinite():
    task = TASKS["F01"]
    data = [
        (s.key, k, p, p.low) for s in task.scenarios for k, _ in corners(task) for p in s.checks
    ]
    assert grade.assess(task, data)["passed"]
    for values in [data[:-1], data + data[:1], [(*data[0][:3], float("nan")), *data[1:]]]:
        with pytest.raises(spice.SimulatorError):
            grade.assess(task, values)
    data[-1] = (*data[-1][:3], -1)
    result = grade.assess(task, data)
    assert result["nominal_passed"] and not result["passed"] and result["worst_margin"] < 0


def test_archive_missing_cases_and_fabricated_numeric_results():
    cases = manifest()
    assert len(cases) == len({x["sha256"] for x in cases}) == 1512
    rows = [dict(id=row["id"], status="missing") for row in cases]
    with pytest.raises(ValueError):
        calibration.summarize(rows[:-1], cases)
    rows[0].update(status="measured", warnings={}, values=[0.0] * 20)
    result = calibration.summarize(rows, cases)
    assert not result["accepted"] and result["counts"]["missing"] == 1511
    assert result["counts"]["probe_disagreements"] > 0
    assert result["counts"]["error_limit_exceeded"] == 20
    rows[0]["values"][0] = float("inf")
    with pytest.raises(ValueError):
        calibration.summarize(rows, cases)
