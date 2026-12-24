"""Check public records in CI even on hosts without KiCad. No model or network."""

import json
from pathlib import Path

import pytest

from copperloop.benchmark.dataset import load
from copperloop.benchmark.metrics import aggregate

RECORDS = Path(__file__).parents[1] / "docs" / "benchmark"


def read(name):
    return json.loads((RECORDS / f"{name}.json").read_text(encoding="utf-8"))


def test_each_golden_plan_agrees_with_the_case_and_measurement():
    dataset = load()
    reference = read("verification")
    assert reference["dataset"] == dataset.version
    assert reference["plan_count"] == sum(len(c.task().plans) for c in dataset.cases)
    for case, item in zip(dataset.cases, reference["cases"], strict=True):
        assert item["id"] == case.id and item["layout"] == case.layout
        assert item["target_pct"] == case.target and item["inset_mm"] == case.inset
        assert not item["problems"]
        assert len(case.solution_indices) == item["solutions"]
        for n, (plan, measurement) in enumerate(
            zip(case.task().plans, item["plans"], strict=True), 1
        ):
            assert plan.layer == measurement["layer"]
            assert plan.clearance_mm == measurement["clearance_mm"]
            assert measurement["passed"] == (n in case.solution_indices)
            # Only compare the rounded figure away from the precision boundary.
            if abs(measurement["coverage_pct"] - case.target) > 0.005:
                assert measurement["passed"] == (measurement["coverage_pct"] >= case.target)


@pytest.mark.parametrize("strategy", ["fixed", "density", "feedback"])
def test_published_results_use_only_measured_legal_plans(strategy):
    data = load()
    summary = read(strategy)
    assert summary["strategy"] == strategy and summary["dataset"] == data.version
    assert summary["metrics"] == aggregate(summary["cases"])
    records = read("verification")
    for case, reference, result in zip(data.cases, records["cases"], summary["cases"], strict=True):
        assert result["id"] == case.id and result["category"] == case.category
        assert result["budget"] == case.attempts
        attempts = result["attempts"]
        assert len(attempts) <= case.attempts
        if result["error"]:
            assert result["status"] == "error" and result["score"] == 0
            continue
        assert attempts and result["first_pass"] == attempts[0]["passed"]
        assert result["score"] == attempts[-1]["score"]
        assert len({(a["layer"], a["clearance_mm"]) for a in attempts}) == len(attempts)
        assert not any(a["passed"] for a in attempts[:-1])
        for a in attempts:
            assert a in reference["plans"]
        if not case.control:
            assert (result["status"] == "passed") == attempts[-1]["passed"]
