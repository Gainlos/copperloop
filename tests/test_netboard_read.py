import copy
import shutil
from pathlib import Path

import pytest

from copperloop.netboard import evidence, runner
from copperloop.netboard import recover as r
from copperloop.netwindow import nodes

DIR = Path("docs/evaluation/v105")


@pytest.fixture(scope="module")
def report():
    return runner.load(DIR)


def test_project_grades(report):
    meta, rows = report
    result = runner.summary(rows)
    assert len(result["electrically_passing"]) == 9
    assert result["electrically_rejected"] == ["N04", "N11", "N12", "N13"]
    assert result["native_checks"] == 52 and not result["reran_native"]
    assert result["max_warnings"] == {"9.0.8": 0, "10.0.8": 13}
    assert rows[0]["mm"] == rows[12]["mm"] == 236.822
    assert rows[0]["feasible"] == rows[12]["feasible"] == 27
    assert rows[12]["margins"][7] < 0 <= rows[0]["margins"][7]
    controls = meta["deliveries"]["controls"]
    assert controls["missing_HIGH"] == "generated route"
    assert controls["missing_BRAKE"] == "protected board"
    assert controls["move_V5"] == controls["label"] == "diagram vs pads"


def test_ports():
    assert r.pinout(nodes.TOPOLOGIES[0]) == r.readback.INDEX
    assert len({r.pinout(top) for top in nodes.TOPOLOGIES}) == 12
    assert r.changed_nets(nodes.TOPOLOGIES[0]) == []
    assert r.changed_nets(("HIGH", "LOW", "V12")) == ["GND", "HIGH", "LOW", "V12", "V5"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", "9.0.7"),
        ("refilled", False),
        ("opens", 1),
        ("parity", 1),
        ("pinout", "bad"),
        ("connections", 33),
        ("errors", ["broken"]),
        ("components", 14),
        ("excellon", 2),
        ("gerbers", ["a"] * 9),
    ],
)
def test_native_defects(report, field, value):
    sample = report[0]["deliveries"]["batch"]["N04"]
    reports = copy.deepcopy(sample["reports"])
    reports[0][field] = value
    with pytest.raises(ValueError):
        r.native(reports, sample["check"]["pinout"])


@pytest.mark.parametrize("field", ("erc", "drc"))
def test_violations(report, field):
    sample = report[0]["deliveries"]["batch"]["N06"]
    values = copy.deepcopy(sample["reports"])
    values[1][field]["error"]["open"] = 1
    with pytest.raises(ValueError):
        r.native(values, sample["check"]["pinout"])


@pytest.mark.parametrize(
    "change", ("drop", "pinout", "changed", "design", "topology", "margins", "points", "reports")
)
def test_reject_changed_decision(report, change):
    batch = copy.deepcopy(report[0]["deliveries"]["batch"])
    job = batch["N03"]
    if change == "drop":
        del batch["N02"]
    elif change == "reports":
        job["reports"] = batch["N02"]["reports"]
    else:
        job["check"][change] = batch["N06"]["check"][change]
    ref = runner.core._read_record(DIR.parent / "v104/study.json")["summary"]
    with pytest.raises(ValueError):
        evidence.rows(batch, ref)


@pytest.mark.parametrize("name", ("PLAN.md", "study.json"))
def test_reject_changed_record(tmp_path, name):
    dest = tmp_path / "v105"
    shutil.copytree(DIR, dest)
    (dest / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        runner.load(dest)
