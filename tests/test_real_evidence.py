"""Verify the published three-board measurements in CI with no KiCad, network or model."""

import json
from pathlib import Path

import pytest

from copperloop.benchmark.metrics import aggregate, result_row
from copperloop.real.dataset import load_real

DOCS = Path(__file__).parents[1] / "docs" / "real"


def read(stem):
    return json.loads((DOCS / f"{stem}.json").read_bytes())


def test_all_real_plans_and_no_ops_match_the_labels():
    suite = load_real()
    verified = read("verification")
    assert suite.version == verified["dataset"]
    assert sum(c.attempts for c in suite.cases) == verified["plan_count"] == 30
    for case, row in zip(suite.cases, verified["cases"], strict=True):
        assert case.id == row["id"] and case.layout == row["project"]
        assert case.target == row["target_pct"]
        assert row["input_unconnected"] == int(case.repair)
        assert row["noop_score"] == 0 and not row["problems"]
        for i, (plan, result) in enumerate(zip(case.task().plans, row["plans"], strict=True), 1):
            assert result["plan"] == plan.model_dump(mode="json")
            g = result["grade"]
            assert g["passed"] == all(g["checks"].values()) == (i in case.solutions)
            assert g["coverage_pct"] == min(g["per_layer_pct"].values())
            assert g["score"] == sum(g["points"].values())
            if case.layout == "midi":
                assert set(g["per_layer_pct"]) == {"F.Cu", "B.Cu"}
            if case.guard:
                assert g["checks"]["via_gap"] == (g["via_gap_mm"] >= case.guard.gap_mm)
                if not g["checks"]["via_gap"]:
                    assert g["score"] == 0 and g["checks"]["minimum_coverage"]
            if case.control:
                assert g["score"] == 0 and g["coverage_pct"] == 100 and g["unconnected"] == 1


@pytest.mark.parametrize("strategy", ["fixed", "smallest", "feedback"])
def test_every_attempt_matches_a_real_independently_refilled_board(strategy):
    dataset = load_real()
    verified = read("verification")
    summary = read(strategy)
    assert summary["kicad"] == verified["kicad"]
    assert summary["strategy"] == strategy and summary["dataset"] == dataset.version
    assert summary["selected"] == len(dataset.cases)
    assert aggregate(summary["cases"]) == summary["metrics"]
    for case, ref, record in zip(dataset.cases, verified["cases"], summary["cases"], strict=True):
        attempts = []
        for attempt in record["attempts"]:
            (match,) = [
                m for m in ref["plans"] if m["plan"]["clearance_mm"] == attempt["clearance_mm"]
            ]
            assert match["plan"] in [
                p.model_dump(mode="json") for p in case.task().remaining(attempts)
            ]
            assert case.task().budget(attempts) > 0
            failed = [k for k, v in match["grade"]["checks"].items() if not v]
            attempts.append({**match, "failed_checks": failed})
        outcome = {"attempts": attempts, "usage": record["usage"]}
        assert result_row(case, case.attempts, outcome) == record


def test_negative_control_requires_evidence_of_the_intended_fault():
    case = load_real().select(["rz-11"])[0]
    ref = next(r for r in read("verification")["cases"] if r["id"] == case.id)
    attempt = ref["plans"][0]
    attempt["failed_checks"] = ["drc_clean", "locality"]
    outcome = {"attempts": [attempt], "usage": None}
    assert result_row(case, 1, outcome)["status"] == "exhausted"
    attempt["grade"].update(errors=1, unconnected=0)
    assert result_row(case, 1, outcome)["status"] == "inconclusive"
