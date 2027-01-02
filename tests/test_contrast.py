from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.contrast import analysis, experiment, grid

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v44"


def test_coverage_and_reachability_are_different_quantities():
    details = analysis.load(ROOT)
    assert details["totals"]["population"] == 4284
    assert details["totals"]["distinct_filesets"] == 64
    assert details["totals"]["audit_starts"] == 24
    assert details["totals"]["audit_assignments"] == 168
    assert len(details["strata"]) == 12
    assert sum(v["size"] for v in details["strata"].values()) == 4284
    grid_counts = details["analytical"]

    def total(field):
        return sum(row[field] for row in grid_counts.values())

    assert total("clean") == 53
    assert total("nominal_misses") == 57
    assert total("reachable") == 89
    assert total("forced/damage") == 25
    assert total("forced/repair") == total("full_nearest/repair") == 23
    assert total("nominal/repair") == 31
    assert total("no_short/repair") == 70
    assert total("full/repair") == 82 and total("full/damage") == 0
    for arm, counts in details["native"]["decisions"].items():
        assert (
            counts["repair"]
            + counts["preserved"]
            + counts["damage"]
            + counts["still_failing"]
            + counts["unresolved"]
            == 24
        )
        assert sum(details["native"]["against_full"][arm].values()) == 24


@pytest.mark.parametrize(
    "key",
    ["39k-100n", "47k-220n", "680k-1u-330k", "10k-1n", "1M-1u-1M", "47k-100n", "39k-120n-470k"],
)
def test_frozen_gates_match_fresh_analytic_execution(key):
    mask = parse((ROOT / "gates.json").read_bytes())[key]
    assert grid.measure(key) == mask
    decisions = grid.choices(key, grid.feedback(mask))
    assert decisions["keep"] == key
    assert grid.identity(grid.draft(key)) == key
    if key == "39k-100n":
        assert decisions["nominal"] == key and decisions["full"] == "39k-120n"
        assert decisions["full_nearest"] == "33k-100n"


def test_omitting_a_fault_test_does_not_claim_it_was_checked():
    reports = grid.feedback(grid.measure("10k-1n"))
    assert "short_ma" in reports["full"]["rows"][0]["failed"]
    assert not grid.SHORT.intersection(reports["no_short"]["limits"])
    assert len(reports["nominal"]["rows"]) == 1


@pytest.mark.parametrize("value", ["0" * 26, "z" * 27, "200" * 9, "-10" * 9, "001 " * 9])
def test_reject_invalid_or_extraneous_mask(value):
    with pytest.raises(ValueError):
        grid.feedback(value)


def inputs():
    return tuple(parse((ROOT / f).read_bytes()) for f in ("assignments.json", "measurements.json"))


def test_assignment_frozen_before_native_runs():
    plan, data = inputs()
    assert digest(canonical(plan)) == data["assignment"] == analysis.PLAN
    assert experiment.lock(ROOT) == analysis.POLICY
    assert len(set(experiment.assignments(plan["allocation"]))) == 64
    start = next(iter(plan["allocation"]["selected"]))
    plan["allocation"]["selected"][start]["full"] = "10k-1n"
    with pytest.raises(ValueError, match="measurement_scope"):
        analysis.inspect(ROOT, plan, data)


def test_tampered_receipts_and_moved_verdict():
    plan, data = inputs()
    cases = data["cases"]
    first, second = list(cases)[:2]
    altered = deepcopy(data)
    altered["cases"][first] = cases[second]
    with pytest.raises(ValueError, match="assignment_binding"):
        analysis.inspect(ROOT, plan, altered)
    cases[first]["electrical"]["passed"] = not cases[first]["electrical"]["passed"]
    with pytest.raises(ValueError, match="invalid extension"):
        analysis.inspect(ROOT, plan, data)


def test_disputed_delivery_changes_all_relevant_pairs():
    plan, data = inputs()
    init = next(iter(plan["allocation"]["selected"]))
    observed = {k: dict(status=v["status"]) for k, v in data["cases"].items()}
    observed[init] = dict(status="unresolved")
    counts = analysis.transitions(plan["allocation"]["selected"], observed)
    assert all(row["unresolved"] >= 1 for row in counts.values())
    assert counts["keep"]["edits"] == 0 and counts["full"]["tests"] == 216
    assert counts["nominal"]["tests"] == 24


@pytest.mark.parametrize(
    "start,end,label",
    [
        ("pass", "pass", "preserved"),
        ("electrical_failure", "pass", "repair"),
        ("unresolved", "pass", "unresolved"),
        ("pass", "unresolved", "unresolved"),
        ("electrical_failure", "electrical_failure", "still_failing"),
        ("pass", "physical_failure", "damage"),
    ],
)
def test_paired_transitions(start, end, label):
    assert analysis.matched(start, end) == label
