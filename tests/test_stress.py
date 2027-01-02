"""Verify uniqueness, dimensional validity and fault attribution for D05."""

import json
from itertools import islice
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.design import network
from copperloop.design.contract import VALUES
from copperloop.functional.spice import SimulatorError
from copperloop.stress import audit, enumeration, study, window
from copperloop.stress.brief import BURST, COMBINED, EARLY, ORIGINAL, SAG, STRESS

ROOT = Path(__file__).parents[1] / "docs/evaluation/v17"


def test_new_problem_preserves_every_original_check(tmp_path):
    assert SAG.checks == EARLY.checks[:-1]
    assert ORIGINAL.scenarios == (SAG, BURST)
    assert COMBINED.width_us == SAG.width_us and COMBINED.sink_a == BURST.sink_a
    assert [c.us for c in COMBINED.checks] == list(range(25, 1001, 25))
    assert main(["design", "export", "D05", "--out", str(tmp_path / "task")]) == 0
    assert json.loads((tmp_path / "task/requirements.json").read_bytes())["key"] == "D05"


@pytest.mark.parametrize(("n", "size"), [(1, 2), (2, 14), (3, 99)])
def test_multigraph_identity_and_component_families(n, size):
    seen = set()
    for task, rows in enumeration.graphs(n):
        graph = network.graph_key(task)
        assert not network.problems(task) and graph not in seen
        seen.add(graph)
        for assigned in islice(enumeration.assignments(task, rows), 60):
            assert assigned.keys() == task.initial.keys()
            assert all(v in VALUES[k[0]] for k, v in assigned.items())
    assert len(seen) == size


def test_parallel_assignments_and_mixed_order_have_distinct_units():
    cases = {network.graph_key(t): (t, rows) for t, rows in enumeration.graphs(2)}
    parallel = enumeration.assignments(*cases["R(OUT,VIN) R(OUT,VIN)"])
    n = len(VALUES["R"])
    assert len(list(parallel)) == n * (n + 1) // 2
    task, rows = cases["C(GND,OUT) R(OUT,VIN)"]
    assignments = list(enumeration.assignments(task, rows))
    assert len(assignments) == len(VALUES["R"]) * len(VALUES["C"])
    assert {"R1": "470R", "C2": "4.7u"} in assignments


def test_full_graph_census_and_ablation_ledger():
    result = study.enumerate_all()
    assert result == json.loads((ROOT / "census.json").read_bytes())
    totals = [item["counts"] for item in result["sizes"]]
    assert [r["prior"] for r in totals] == [0, 2, 169]
    assert [r["minus_early"] for r in totals] == [0, 2, 161]
    assert all(r["nominal"] == r["all"] == 0 for r in totals)
    assert sum(r["eligible"] for r in totals) == 354164


def test_delivery_sweep_and_archive_status():
    r = audit.check(ROOT / "controls")
    assert r["probes"] == 4183 and not r["disagreements"] and r["accepted"]
    cases = {x["arm"]: x for x in r["results"]}
    for arm in ("joint", "alternate"):
        diag = cases[arm]["diagnostic"]
        assert not diag["below_limit"] and diag["max_error"] < 1e-6
        assert cases["prior_" + arm]["worst"]["prior"]["margin"] > 0
    near = cases["nearest_3"]["worst"]
    assert [key for key, v in near.items() if v["margin"] < 0] == ["early"]


def test_diagnostic_is_not_a_scoring_gate():
    records = json.loads((ROOT / "controls/measurements.json").read_bytes())
    original = next(r for r in records if r["arm"] == "joint")["evidence"]
    primary = original["native"]
    from copperloop.design import solver

    design = dict(
        solver._layout(("RC", "RC")), bom={"R1": "220R", "R2": "220R", "C1": "4.7u", "C2": "4.7u"}
    )
    row = dict(arm="joint", task=STRESS.key, design=design)
    original["window"]["nominal"]["volts"] -= 0.8
    r = audit._score(row, original)
    assert r["passed"] and not r["accepted"] and r["diagnostic"]["below_limit"]
    assert primary["topology"] == []


@pytest.mark.parametrize(
    "log",
    [
        "",
        "cm1 = 4.8 at= 0.1",
        "cm1 = nan at= 0.0002",
        "cm1 = 4.8 at= 0.0002\ncm1 = 4.8 at= 0.0002",
        "Warning: failed\ncm1 = 4.8 at= 0.0002",
    ],
)
def test_missing_or_implausible_minimum_never_receives_credit(log):
    with pytest.raises(SimulatorError):
        window.parse(log, ["nominal"])
