import csv
import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop import harbor
from copperloop.cli import main
from copperloop.functional.fixture import InvalidArtifact
from copperloop.replacement import assembly, assessment, audit, grade, spec, study
from copperloop.suite.audit import read

DOCS = Path(__file__).resolve().parents[1] / "docs/evaluation"
DATA = DOCS / "v25/controls"


def test_analytic_population():
    numbers = assessment.census()
    assert numbers["combinations"] == 32768 and numbers["local"] == 120
    assert (numbers["stock"], numbers["budget"]) == (17, 50)
    assert len(numbers["solutions"]) == 1
    assert numbers["solutions"][0]["total_cents"] == 3000
    original = read(DOCS / "v19/controls/measurements.json")
    for row in original["trials"] if isinstance(original, dict) else original:
        if row["arm"] == "joint":
            key = row["task"]
            assert row["evidence"]["patch"] == spec.BASES[key]["patch"]
            assert row["evidence"]["physical"]["saved_sha256"] == spec.BASES[key]["saved_sha256"]


def test_circuit_and_mechanical_faults_are_separate():
    for arm, choices in study.controls().items():
        if arm == "unlinked":
            continue
        boards = {
            key: assessment.branch(key, *choice, assembly.expected(key), crosscheck=True)
            for key, choice in choices.items()
        }
        result = assessment.verdict(choices, boards)
        assert result["failed"] == audit.FAILURES[arm]
        assert result["passed"] is (arm == "joint")
        if arm == "backwards":
            assert result["measurements"] == 57 and not boards["L02"]["gates"]["polarity"]
        if arm == "perpendicular":
            assert result["measurements"] == 38
            assert "polarity" not in boards["L02"]["gates"]


def test_rating_and_shared_stock_misses():
    local = study.assignment("local")
    assert assessment.allocation(local)["shortage"] == {"BX1": 400}
    sequential = study.assignment("sequential")
    assert assessment.allocation(sequential)["total_cents"] == 3200
    x = assessment.branch("L01", "BX4", 90, assembly.expected("L01"))
    assert x["gates"]["on"] and not x["gates"]["led_rating"]
    assert x["values"][0] < 0.0018 < x["peak_a"]


@pytest.mark.parametrize(
    "change",
    [
        "quantity",
        "duplicate",
        "wrong_ref",
        "sku",
        "missing",
        "float_angle",
        "unlinked",
        "symlink",
        "huge",
        "header",
        "misplaced_columns",
    ],
)
def test_manifests_are_linked_and_bounded(tmp_path, change):
    solution = study.controls()["joint"]
    assembly.write(tmp_path, solution)
    assert assembly.read(tmp_path)[0] == solution
    path = tmp_path / ("bom.csv" if change == "quantity" else "placements.csv")
    rows = list(csv.reader(path.read_text().splitlines()))
    if change == "quantity":
        rows[1][3] = "199"
    if change == "duplicate":
        rows.append(rows[1])
    if change == "wrong_ref":
        rows[2][1] = "D911"
    if change == "sku":
        rows[3][2] = "unknown"
    if change == "unlinked":
        rows[1][2] = "ORIG"
    if change == "missing":
        rows.pop()
    if change == "float_angle":
        rows[1][3] = "90.0"
    if change == "header":
        rows[0][-1] = "angle"
    if change == "misplaced_columns":
        rows[2].append("x")
    with path.open("w") as f:
        csv.writer(f).writerows(rows)
    if change == "symlink":
        target = path.rename(tmp_path / "link")
        path.symlink_to(target)
    if change == "huge":
        path.write_text("a" * 4097)
    with pytest.raises(InvalidArtifact):
        assembly.read(tmp_path)


def test_archive_coverage():
    assert main(["replacement", "check", str(DATA)]) == 0
    result = audit.check(DATA)
    assert result["accepted"] and result["passed"] == 1 and result["failed_tasks"] == 13
    assert result["physical_boards"] == 39 and result["blocked"] == 5
    assert result["measurements"] == 34 * 19 and not result["conflicts"]


@pytest.mark.parametrize(
    "field", ["pads", "values", "hash", "malformed", "missing", "contradiction"]
)
def test_reject_record_tampering(field):
    data = read(DATA / "evidence.json")
    row = data["trials"]["joint"]["L01"]
    if field == "pads":
        row["pads"]["GND"][0] += 10
    elif field == "values":
        row["values"] = None
    elif field == "hash":
        row["saved_sha256"] = "a" * 64
    elif field == "malformed":
        data["trials"]["unlinked"]["reason"] = "timeout"
    elif field == "missing":
        del data["trials"]["contacts"]
    else:
        data["trials"]["contacts"]["L01"]["values"] = deepcopy(row["values"])
    with pytest.raises(ValueError):
        audit.summarize(data)


def test_solver_disagreement_is_not_a_failed_task():
    data = read(DATA / "evidence.json")
    data["trials"]["joint"]["L01"]["values"][0] = 0
    summary = audit.summarize(data)
    assert summary["conflicts"] == summary["ungraded"] == 1
    assert summary["passed"] == 0 and not summary["accepted"]


def test_harbor_preserves_two_public_files_and_no_solution(tmp_path, monkeypatch):
    def sample(demos, out, starter):
        out.mkdir(parents=True)
        assembly.write(out, starter)
        (out / "requirements.json").write_text(json.dumps(spec.public()))
        (out / "instruction.md").write_text("Replace D910")

    monkeypatch.setattr(grade, "export", sample)
    public = tmp_path / "public"
    harbor.bundle("replacement", "K01", tmp_path, "lab:current", public)
    assert not (public / "solution").exists()
    assert assembly.read(public / "environment/public")[0] == study.assignment("unchanged")
    assert "replacement grade K01 /work --out" in (public / "tests/test.sh").read_text()
    private = tmp_path / "private"
    harbor.bundle("replacement", "K01", tmp_path, "lab:current", private, oracle=True)
    assert assembly.read(private / "solution")[0] == study.controls()["joint"]


def test_verified_public_participants():
    from hashlib import sha256
    from runpy import run_path

    folder = DOCS.parents[1] / "participants"
    participant = run_path(str(folder / "supply.py"))
    archive = read(DATA.parent / "participants.json")
    version = sha256(
        b"".join(
            sha256((folder / name).read_bytes()).digest() for name in ("receiver.py", "supply.py")
        )
    ).hexdigest()
    assert archive["program_sha256"] == version
    for policy, control in (("greedy", "sequential"), ("global", "joint")):
        result = archive["trials"][policy]
        trace = result["trace"]
        for key, measures in trace["bindings"].items():
            assert measures["cathode"] == assembly.expected(key)["GND"]
            assert measures["resistance"] == (820 if key == "L02" else 1800)
        replayed = participant["propose"](spec.public(), trace["bindings"], policy)
        assert json.loads(json.dumps(replayed["options"])) == trace["options"]
        assert replayed["assignment"] == trace["assignment"] == study.controls()[control]
        assert result["probes"] == 57
        assert result["failed"] == audit.FAILURES[control]
