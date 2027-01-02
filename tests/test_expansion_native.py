"""Physical CI for preserving an operating circuit while adding a second output."""

import json
import shutil

import pytest

from copperloop.expansion import audit, grade, physical, study

pytestmark = pytest.mark.skipif(
    not (shutil.which("kicad-cli") and shutil.which("ngspice")),
    reason="requires native coupled supply checks",
)


@pytest.fixture(scope="module")
def controls(tmp_path_factory):
    return study.selected(), physical.original(tmp_path_factory.mktemp("sensor") / "prior")


@pytest.mark.parametrize(
    "key", ["unchanged", "gap", "isolated", "nominal", "joint", "alternate", "fault"]
)
def test_preservation_and_functional_interaction(key, controls, tmp_path):
    cases, prior = controls
    patch = cases[key]
    path = tmp_path / "patch.json"
    path.write_text(json.dumps(patch))
    expected = grade.evaluate(path, tmp_path / "evidence", before=prior)
    record = audit.intake(tmp_path, patch, prior)
    row = audit.point(key, patch, record)
    assert audit.matches(row) and row["passed"] is expected["passed"]
    if key == "joint":
        assert row["probes"] == 3965
        (tmp_path / "evidence/sag.log").write_text("corrupt")
        with pytest.raises(ValueError, match="artifacts"):
            audit.intake(tmp_path, patch, prior)
    if key == "fault":
        assert {k for k, v in row["gates"].items() if not v} == {"accessory_fault"}


def test_unchanged_geometry_includes_old_values_and_traces(controls, tmp_path):
    options, prior = controls
    data = options["joint"]
    physical.create(data, tmp_path)
    board = tmp_path / "submission.kicad_pcb"
    body = board.read_text()
    assert "(width 0.4)" in body
    board.write_text(body.replace("(width 0.4)", "(width 0.38)", 1))
    physical.native.execute(tmp_path)
    gates = physical.inspect(data, tmp_path, prior)["gates"]
    assert not gates["preserved"] and not gates["geometry"]


def test_new_submission_rechecks_all_marginal_readings_and_keeps_the_first_grade(tmp_path):
    from copperloop.expansion import reviewed

    path = tmp_path / "patch.json"
    path.write_text(json.dumps(study.population()["0400"]))
    out = tmp_path / "review"
    record = reviewed.evaluate(path, out)
    assert record["first_status"] == "verification_conflict"
    assert record["passed"] is False and record["status"] == "electrical_failure"
    assert len(record["probes"]) == 3 and len(record["changes"]) == 1
    assert reviewed.check(out)["status"] == "electrical_failure"
    assert json.loads((out / "evidence/grade.json").read_bytes())["passed"] is None
    record["probes"].pop()
    (out / "grade.json").write_text(json.dumps(record))
    with pytest.raises(ValueError, match="Missing waveform"):
        reviewed.check(out)
    (out / "evidence/project/bom.csv").write_text("changed")
    with pytest.raises(ValueError, match="Changed review artifacts"):
        reviewed.check(out)
