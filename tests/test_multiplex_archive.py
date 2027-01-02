"""The verified archive cannot silently drop B, relabel a refusal, or switch a board."""

import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.engineering import review
from copperloop.multiplex import archive, dashboard, runner, study, validation
from copperloop.revision import core

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v58"


@pytest.fixture(scope="module")
def data():
    return parse((ROOT / "measurements.json").read_bytes())


def test_whole_archive_and_separate_negative_control():
    report, data = archive.load(ROOT, with_data=True)
    r = report["totals"]
    assert r["calibrated"] and r["controls"] == r["controls_confirmed"] == 12
    assert r["batches"] == 2 and r["native_per_batch"] == [25, 25]
    assert r["nodal_corners_first"] == 43008 and r["spice_cases_first"] == 210
    assert r["delivered"] == dict(carry=1, fixed=3, middle=4, joint=4)
    assert r["conflict_abstentions"] == dict(carry=False, fixed=True, middle=True, joint=True)
    assert r["statuses"] == {"abstained": 3, "pass": 12, "electrical_failure": 5}
    assert r["holdouts"] == r["model_calls"] == r["fresh_native"] == 0
    shared = report["rows"]["shared/joint"]
    baseline = report["rows"]["shared/middle"]
    assert shared["cost"] < baseline["cost"] and shared["track_mm"] + 10 == baseline["track_mm"]
    assert shared["work"] > baseline["work"] and shared["margin"] > baseline["margin"]
    assert len(data["decisions"]) == 20
    assert report["rows"]["shared/fixed"]["assemblies"]["A"]["status"] == "pass"
    assert report["rows"]["shared/fixed"]["assemblies"]["B"]["failures"] == ["settle"]


@pytest.mark.parametrize(
    "name", ["protocol.json", "summary.json", "repeat.json", "measurements.json", "results.lock"]
)
def test_no_unbound_batch_bytes(tmp_path, name):
    p = tmp_path / "v58"
    shutil.copytree(ROOT, p)
    with (p / name).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="multiplex_lock"):
        archive.load(p)


@pytest.mark.parametrize("change", ["plan", "permission", "sent", "charge", "query"])
def test_guest_fails_closed(data, change):
    key = "shared/joint"
    d = deepcopy(data["decisions"][key])
    if change == "plan":
        d["submission"]["positions"]["B"] = 2
    elif change == "permission":
        d["environment"]["project"] = True
    elif change == "sent":
        d["trace"]["sent"][0] += 1
    elif change == "charge":
        d["submission"]["work"]["used"] = 0
    else:
        d["queries"].append("hint")
    with pytest.raises(ValueError):
        validation.guest(key, d)


@pytest.mark.parametrize(
    "change",
    [
        "case",
        "tag",
        "status",
        "site",
        "old",
        "size",
        "scope",
        "slack",
        "copper",
        "cut",
        "stimulus",
        "sim",
        "metric",
        "assembly",
    ],
)
def test_independent_gates(data, change):
    key = "shared/joint"
    tag = data["assignments"][key]["B"]
    job, files = runner.projects(data, key)["B"]
    r = deepcopy(data["grades"][tag])
    pcb = r["physical"]
    if change == "case":
        job = "balanced/A"
    elif change == "tag":
        r["submitted"] = "0" * 64
    elif change == "status":
        r["status"] = "electrical_failure"
    elif change == "site":
        pcb["site"] = 2
    elif change == "old":
        pcb["before"]["saved"] = pcb["after"]["saved"]
    elif change == "size":
        pcb["after"]["structure"]["linked"] = 9
    elif change == "scope":
        pcb["preservation"]["passed"] = False
    elif change == "slack":
        r["measurement"]["bounds"]["min_slack"] = 1.0
    elif change == "copper":
        pcb["geometry"]["track_mm"] = 0
    elif change == "cut":
        r["decoder_margins"] = [0] * 3
    elif change == "stimulus":
        r["requests"].pop()
    elif change == "sim":
        r["simulation"]["case_count"] += 1
    elif change == "metric":
        r["measurement"]["endpoint"]["metrics"]["gap"] = 0.7
    else:
        r["extra_pf"] = 1
    with pytest.raises(ValueError):
        validation.inspect_grade(job, files, r)


def test_no_score_when_either_version_changes(data, monkeypatch):
    monkeypatch.setattr(validation, "inspect", lambda p, d: {k: True for k in d["controls"]})
    copy = deepcopy(data)
    key = "shared/joint"
    copy["grades"][copy["assignments"][key]["B"]]["physical"]["after"]["saved"] = "e" * 64
    d = archive.compare(ROOT, data, copy)
    assert d["rows"][key] == {"status": "disputed"}
    assert d["totals"]["delivered"]["joint"] == 3 and not d["totals"]["calibrated"]
    copy["grades"][copy["controls"]["pulse"]]["physical"]["after"]["saved"] = "a" * 64
    withheld = archive.compare(ROOT, data, copy)
    assert withheld["totals"]["failed_controls"] == ["pulse"]
    assert not any(withheld["totals"]["delivered"].values())
    with pytest.raises(ValueError, match="uncalibrated"):
        dashboard.render(withheld, data, {})


def test_unresolved_budget_and_infrastructure_are_not_abstentions(data):
    d = deepcopy(data)
    key = "shared/joint"
    a = d["grades"][d["assignments"][key]["A"]]
    a["status"] = "unresolved"
    assert archive.outcome(d, key)["status"] == "unresolved"
    d["decisions"][key]["submission"]["status"] = "budget_exhausted"
    assert archive.outcome(d, key)["status"] == "budget_exhausted"
    d["decisions"][key] = {"issue": "offline"}
    assert archive.outcome(d, key)["status"] == "runtime_error"


def test_export_exact_only(data, tmp_path, monkeypatch):
    key = "shared/joint"
    versions = runner.projects(data, key)
    target = tmp_path / "both"
    core._write_snapshot(target, runner.bundle(versions))
    for part in ("A", "B"):
        assert review.files(target / part) == versions[part][1]
    assert (target / "A/decoder.json").read_bytes() == (target / "B/decoder.json").read_bytes()
    assert (target / "A/monitor-bom.csv").read_bytes() == (
        target / "B/monitor-bom.csv"
    ).read_bytes()
    assert (target / "A/carrier.kicad_pcb").read_bytes() != (
        target / "B/carrier.kicad_pcb"
    ).read_bytes()
    monkeypatch.setattr(runner.isolation, "resolve", lambda x: pytest.fail("unexpected_engine"))
    (target / "B/decoder.json").unlink()
    with pytest.raises(ValueError, match="unexpected_project"):
        runner.verify(data, key, versions, "x", target, tmp_path / "new")
    with pytest.raises(ValueError, match="no_delivery"):
        runner.projects(data, "conflict/joint")


def test_reuse_must_be_same_fixture_and_identical_files(data):
    tags, _, _ = study.inputs_for(data["decisions"])
    assert tags["balanced/carry"]["A"] == tags["shared/carry"]["A"]
    assert tags["shared/carry"]["A"] != tags["shared/carry"]["B"]
    assert tags["headroom/carry"]["A"] != tags["balanced/carry"]["A"]
