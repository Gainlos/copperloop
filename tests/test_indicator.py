import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.functional.fixture import InvalidArtifact
from copperloop.indicator import audit, electrical, grade, layout, patch, physical, study
from copperloop.indicator.spec import ORDERS, ends

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v19/controls"


def candidate():
    proposal = layout._proposal((13, 20), (16, 20), 24, 0, 1)
    return dict(proposal, resistor="1.8k", led="RED", reverse=False)


def test_polarized_package_and_strict_integer_handling():
    p = candidate()
    assert patch.validate(p) == p
    assert ends(p["place"]["D910"]) == [(16, 25), (16, 23)]
    assert ends([14.123456, 15, "E"]) == [(13.123456, 15), (15.123456, 15)]
    for edit in [
        {"resistor": '1k") (segment'},
        {"resistor": []},
        {"led": {}},
        {"reverse": 1},
        {"remove": ["Q1"]},
        {"paths": [[], [], [[1, 1], [3, 2]]]},
        {"paths": [[], [], [[1, 1], [44, 1]]]},
        {"paths": [[], [], [[True, 1], [4, 1]]]},
        {"place": {**p["place"], "R910": [1.0000001, 2, "S"]}},
    ]:
        with pytest.raises(InvalidArtifact):
            patch.validate(p | edit)


def test_small_regular_files_only(tmp_path):
    src = tmp_path / "x"
    link = tmp_path / "linked"
    src.write_text("{}")
    link.symlink_to(src)
    with pytest.raises(InvalidArtifact):
        patch.read(link)
    for raw in ('{"led":1,"led":1}', "[]", "{}" + " " * 8191, "[" * 3000):
        src.write_text(raw)
        with pytest.raises(InvalidArtifact):
            patch.read(src)


@pytest.mark.parametrize("order", ORDERS.values(), ids=ORDERS)
def test_nonlinear_current_supply_and_ranking(order):
    options = electrical.select(order)
    assert len(options) >= 2
    _, _, led, r = options[0]
    ok = electrical.interpret(order, led, r, False)
    assert all(ok["gates"].values()) and len(ok["measurements"]) == 19
    assert not electrical.interpret(order, led, r, True)["gates"]["on"]
    for x in (False, True):
        assert electrical.predict("short", 5, 2000, 1e-19, x) == 0.0025
    assert not electrical.interpret(order, "RED-TRAY", r, False)["gates"]["stock"]
    values = [v["current_a"] for v in ok["measurements"]]
    values[0] += 0.00001
    assert not electrical.interpret(order, led, r, False, values)["agreement"]
    for broken in (values[1:], [float("nan")] + values[1:]):
        with pytest.raises(ValueError):
            electrical.interpret(order, led, r, False, broken)


def test_protection_and_unmeasurable_are_separate():
    baseline = dict(pins="x", warnings="w")
    assert physical.preserved(baseline, baseline | dict(warnings="y"))
    assert not physical.preserved(baseline, baseline | dict(pins="y"))
    with pytest.raises(ValueError):
        grade.result({"gates": {"added": True, "native_clean": False}}, {"gates": {}})


def test_archive_plan_and_mutation(tmp_path):
    assert main(["indicator", "list"]) == main(["indicator", "check", str(ARCHIVE)]) == 0
    result = audit.check(ARCHIVE)
    assert result["passes"] == dict(unchanged=0, one_k=0, joint=3, alternate=3)
    assert len(result["trials"]) == len(study.plan()["trials"]) == 30
    assert result["measurements"] == 3 * 7 * 19 and result["disagreements"] == 0
    data = json.loads((ARCHIVE / "measurements.json").read_bytes())
    positive = next(t["evidence"] for t in data if t["arm"] == "joint")
    corrupted = deepcopy(data)
    corrupted[0]["arm"] = "joint"
    with pytest.raises(ValueError, match="order"):
        audit.summarize(corrupted)
    positive["values"][0] = 0
    assert not audit.summarize(data)["accepted"]
    positive["physical"]["readback"]["pins"] = "corrupt"
    with pytest.raises(ValueError, match="preservation"):
        audit.summarize(data)
