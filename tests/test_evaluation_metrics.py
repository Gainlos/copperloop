import json
from pathlib import Path

import pytest

from copperloop.evaluation.metrics import OUTCOMES, summarize


def row(
    task="a",
    project="P1",
    split="development",
    arm="agent",
    regime="direct",
    provider="local",
    model="m",
    api_protocol="local",
    reasoning_effort="none",
    repeat=1,
    status="passed",
    input_tokens=10,
    output_tokens=5,
    elapsed_s=1.0,
    attempts=None,
):
    if attempts is None:
        attempts = [{"passed": True, "outcome": "passed"}] if status == "passed" else []
    return dict(
        task=task,
        project=project,
        split=split,
        arm=arm,
        regime=regime,
        provider=provider,
        model=model,
        api_protocol=api_protocol,
        reasoning_effort=reasoning_effort,
        repeat=repeat,
        status=status,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        elapsed_s=elapsed_s,
        submissions=len(attempts),
        attempts=attempts,
    )


def rejected(outcome):
    return {"passed": False, "outcome": outcome}


def passed():
    return {"passed": True, "outcome": "passed"}


def test_board_macro_pass_metrics_totals_and_costs():
    rows = [
        row(task="a", project="P1", repeat=1, input_tokens=10, output_tokens=5, elapsed_s=1),
        row(task="a", project="P1", repeat=2, input_tokens=20, output_tokens=10, elapsed_s=2),
        row(task="b", project="P1", repeat=1, input_tokens=30, output_tokens=15, elapsed_s=3),
        row(
            task="b",
            project="P1",
            repeat=2,
            status="runtime_error",
            input_tokens=40,
            output_tokens=20,
            elapsed_s=4,
            attempts=[rejected("topology")],
        ),
        row(
            task="c",
            project="P2",
            repeat=1,
            status="runtime_error",
            input_tokens=50,
            output_tokens=25,
            elapsed_s=5,
            attempts=[rejected("unmeasurable")],
        ),
        row(
            task="c",
            project="P2",
            repeat=2,
            status="budget_exhausted",
            input_tokens=60,
            output_tokens=30,
            elapsed_s=6,
            attempts=[rejected("topology"), rejected("invalid")],
        ),
    ]
    result = summarize(rows, k=2)
    assert list(result) == ["groups", "paired"]
    assert len(result["groups"]) == 1
    group = result["groups"][0]
    assert group["provider"] == "local"
    assert group["model"] == "m"
    assert group["api_protocol"] == "local"
    assert group["reasoning_effort"] == "none"
    assert group["arm"] == "agent"
    assert group["regime"] == "direct"
    assert group["split"] == "development"
    assert group["sessions"] == 6
    assert group["tasks"] == 3
    assert group["passed"] == 3
    assert group["failed_tasks"] == 1
    assert group["runtime_errors"] == 2
    assert group["budget_exhausted"] == 1
    assert group["input_tokens"] == 210
    assert group["output_tokens"] == 105
    assert group["total_tokens"] == 315
    assert group["elapsed_s"] == 21.0
    assert set(group["outcomes"]) == set(OUTCOMES)
    assert group["outcomes"] == {
        "passed": 3,
        "topology": 2,
        "base_failed": 0,
        "no_ground": 0,
        "projection": 0,
        "unmeasurable": 1,
        "invalid": 1,
    }
    # P1 task means: a=1, b=0.5 -> 0.75; P2 task c=0.
    assert group["pass@1"] == pytest.approx((0.75 + 0.0) / 2)
    assert group["pass@k"] == pytest.approx((1.0 + 0.0) / 2)
    assert group["pass^k"] == pytest.approx((0.5 + 0.0) / 2)
    assert group["tokens_per_session"] == pytest.approx(315 / 6)
    assert group["latency_s_per_session"] == pytest.approx(21 / 6)
    assert group["mean_tokens_per_session"] == group["tokens_per_session"]
    assert group["mean_latency_s_per_session"] == group["latency_s_per_session"]
    boards = {board["project"]: board for board in group["boards"]}
    assert list(boards) == ["P1", "P2"]
    assert boards["P1"]["tasks"] == 2
    assert boards["P1"]["sessions"] == 4
    assert boards["P1"]["passed"] == 3
    assert boards["P1"]["failed_tasks"] == 0
    assert boards["P1"]["pass@1"] == pytest.approx(0.75)
    assert boards["P1"]["pass@k"] == pytest.approx(1.0)
    assert boards["P1"]["pass^k"] == pytest.approx(0.5)
    assert boards["P1"]["total_tokens"] == 150
    assert boards["P2"]["tasks"] == 1
    assert boards["P2"]["failed_tasks"] == 1
    assert boards["P2"]["pass@1"] == 0.0
    assert boards["P2"]["pass@k"] == 0.0
    assert boards["P2"]["pass^k"] == 0.0
    assert boards["P2"]["total_tokens"] == 165
    assert json.loads(json.dumps(result)) == result


def test_controls_use_one_trial_and_k_is_not_replicated():
    rows = [
        row(
            arm="naive",
            task="a",
            repeat=1,
            input_tokens=100,
            output_tokens=20,
            elapsed_s=2.0,
        ),
        row(
            arm="solver",
            task="a",
            repeat=1,
            status="runtime_error",
            input_tokens=50,
            output_tokens=10,
            elapsed_s=4.0,
            attempts=[rejected("base_failed")],
        ),
    ]
    result = summarize(rows, k=3)
    groups = {group["arm"]: group for group in result["groups"]}
    naive = groups["naive"]
    assert naive["sessions"] == 1
    assert naive["passed"] == 1
    assert naive["failed_tasks"] == 0
    assert naive["pass@1"] == naive["pass@k"] == naive["pass^k"] == 1.0
    assert naive["tokens_per_session"] == 120.0
    assert naive["latency_s_per_session"] == 2.0
    solver = groups["solver"]
    assert solver["sessions"] == 1
    assert solver["passed"] == 0
    assert solver["failed_tasks"] == 1
    assert solver["pass@1"] == solver["pass@k"] == solver["pass^k"] == 0.0
    assert solver["outcomes"]["base_failed"] == 1
    assert solver["tokens_per_session"] == 60.0
    assert solver["latency_s_per_session"] == 4.0
    assert result["paired"] == []


def test_groups_split_by_full_identity_arm_regime_and_split():
    rows = [
        row(task="a", project="P1", reasoning_effort="none"),
        row(task="a", project="P1", reasoning_effort="high"),
        row(task="a", project="P1", provider="other"),
        row(task="a", project="P1", arm="naive"),
        row(task="a", project="P1", regime="mcp"),
        row(task="b", project="P2", split="holdout"),
    ]
    groups = summarize(rows, k=1)["groups"]
    assert len(groups) == 6
    identities = {
        (
            g["provider"],
            g["model"],
            g["api_protocol"],
            g["reasoning_effort"],
            g["arm"],
            g["regime"],
            g["split"],
        )
        for g in groups
    }
    assert len(identities) == 6
    assert {
        (g["reasoning_effort"], g["provider"], g["arm"], g["regime"], g["split"]) for g in groups
    } == {
        ("none", "local", "agent", "direct", "development"),
        ("high", "local", "agent", "direct", "development"),
        ("none", "other", "agent", "direct", "development"),
        ("none", "local", "naive", "direct", "development"),
        ("none", "local", "agent", "mcp", "development"),
        ("none", "local", "agent", "direct", "holdout"),
    }


@pytest.mark.parametrize("bad_k", [0, -1, True, 1.5])
def test_invalid_k(bad_k):
    with pytest.raises(ValueError):
        summarize([], bad_k)


def test_rejects_non_list_rows():
    with pytest.raises(ValueError):
        summarize({}, 1)


def test_rejects_duplicate_session():
    item = row()
    with pytest.raises(ValueError):
        summarize([item, dict(item)], k=1)


def test_rejects_missing_repeat():
    with pytest.raises(ValueError):
        summarize([row(repeat=1)], k=2)


def test_rejects_repeat_above_k():
    with pytest.raises(ValueError):
        summarize([row(repeat=3)], k=2)


def test_rejects_control_repeat_other_than_one():
    with pytest.raises(ValueError):
        summarize([row(arm="naive", repeat=2)], k=2)


def test_rejects_inconsistent_task_project():
    rows = [
        row(task="a", project="P1", repeat=1),
        row(task="a", project="P2", repeat=2),
    ]
    with pytest.raises(ValueError):
        summarize(rows, k=2)


def test_rejects_inconsistent_task_split():
    rows = [
        row(task="a", project="P1", split="development", repeat=1),
        row(task="a", project="P2", split="holdout", repeat=2),
    ]
    with pytest.raises(ValueError):
        summarize(rows, k=2)


def test_rejects_project_overlap_across_splits():
    rows = [
        row(task="a", project="P1", split="development", repeat=1),
        row(task="b", project="P1", split="holdout", repeat=2),
    ]
    with pytest.raises(ValueError):
        summarize(rows, k=2)


def test_rejects_success_before_end():
    rows = [
        row(
            status="runtime_error",
            attempts=[passed(), rejected("topology")],
        )
    ]
    with pytest.raises(ValueError):
        summarize(rows, k=1)


def test_rejects_status_stop_mismatches():
    bad_rows = [
        row(status="passed", attempts=[rejected("topology")]),
        row(status="runtime_error", attempts=[passed()]),
        row(status="passed", attempts=[]),
        row(status="budget_exhausted", attempts=[passed()]),
    ]
    for bad in bad_rows:
        with pytest.raises(ValueError):
            summarize([bad], k=1)


def test_rejects_attempt_outcome_passed_mismatch_and_invalid_outcome():
    bad_attempts = [
        [{"passed": True, "outcome": "topology"}],
        [{"passed": False, "outcome": "passed"}],
        [{"passed": False, "outcome": "margin_only"}],
    ]
    for attempts in bad_attempts:
        with pytest.raises(ValueError):
            summarize([row(status="runtime_error", attempts=attempts)], k=1)


def test_rejects_submission_count_and_attempt_shape_errors():
    bad = row(status="runtime_error", attempts=[rejected("topology")])
    bad["submissions"] = 2
    with pytest.raises(ValueError):
        summarize([bad], k=1)
    bad = row(status="runtime_error", attempts=[rejected("topology")] * 5)
    with pytest.raises(ValueError):
        summarize([bad], k=1)
    bad = row(status="runtime_error", attempts=[rejected("topology")])
    bad["attempts"] = "not-a-list"
    with pytest.raises(ValueError):
        summarize([bad], k=1)
    bad = row(status="runtime_error", attempts=[{"passed": 1, "outcome": "topology"}])
    with pytest.raises(ValueError):
        summarize([bad], k=1)


def test_rejects_bad_numeric_and_enum_values():
    bad_fields = [
        {"input_tokens": -1},
        {"input_tokens": True},
        {"output_tokens": 1.5},
        {"elapsed_s": -0.1},
        {"elapsed_s": float("nan")},
        {"elapsed_s": True},
        {"split": "test"},
        {"arm": "baseline"},
        {"regime": "other"},
        {"status": "failed"},
        {"repeat": True},
        {"task": ""},
        {"provider": None},
    ]
    for field in bad_fields:
        bad = row()
        bad.update(field)
        if field == {"status": "failed"}:
            bad["attempts"] = []
            bad["submissions"] = 0
        with pytest.raises(ValueError):
            summarize([bad], k=1)


def test_paired_board_level_pass1_delta_complete():
    direct = [
        row(task="a", project="P1", regime="direct", repeat=1),
        row(task="a", project="P1", regime="direct", repeat=2),
        row(task="b", project="P1", regime="direct", repeat=1),
        row(
            task="b",
            project="P1",
            regime="direct",
            repeat=2,
            status="runtime_error",
            attempts=[rejected("topology")],
        ),
        row(task="c", project="P2", regime="direct", repeat=1),
        row(
            task="c",
            project="P2",
            regime="direct",
            repeat=2,
            status="budget_exhausted",
            attempts=[rejected("projection")],
        ),
    ]
    mcp = [
        row(task="a", project="P1", regime="mcp", repeat=1),
        row(task="a", project="P1", regime="mcp", repeat=2),
        row(task="b", project="P1", regime="mcp", repeat=1),
        row(task="b", project="P1", regime="mcp", repeat=2),
        row(task="c", project="P2", regime="mcp", repeat=1),
        row(
            task="c",
            project="P2",
            regime="mcp",
            repeat=2,
            status="runtime_error",
            attempts=[rejected("no_ground")],
        ),
    ]
    result = summarize(direct + mcp, k=2)
    groups = {g["regime"]: g for g in result["groups"]}
    assert groups["direct"]["pass@1"] == pytest.approx((0.75 + 0.5) / 2)
    assert groups["mcp"]["pass@1"] == pytest.approx((1.0 + 0.5) / 2)
    assert len(result["paired"]) == 1
    pair = result["paired"][0]
    assert pair["provider"] == "local"
    assert pair["model"] == "m"
    assert pair["api_protocol"] == "local"
    assert pair["reasoning_effort"] == "none"
    assert pair["arm"] == "agent"
    assert pair["split"] == "development"
    assert pair["complete"] is True
    assert pair["reason"] is None
    assert pair["direct_pass@1"] == pytest.approx(0.625)
    assert pair["mcp_pass@1"] == pytest.approx(0.75)
    assert pair["delta_pass@1"] == pytest.approx(0.125)
    assert pair["delta"] == pair["delta_pass@1"]
    boards = {board["project"]: board for board in pair["boards"]}
    assert list(boards) == ["P1", "P2"]
    assert boards["P1"]["direct_pass@1"] == pytest.approx(0.75)
    assert boards["P1"]["mcp_pass@1"] == pytest.approx(1.0)
    assert boards["P1"]["delta_pass@1"] == pytest.approx(0.25)
    assert boards["P1"]["delta"] == boards["P1"]["delta_pass@1"]
    assert boards["P2"]["direct_pass@1"] == pytest.approx(0.5)
    assert boards["P2"]["mcp_pass@1"] == pytest.approx(0.5)
    assert boards["P2"]["delta_pass@1"] == pytest.approx(0.0)


def test_paired_incomplete_is_flagged_not_compared():
    rows = [
        row(task="a", project="P1", regime="direct", repeat=1),
        row(task="a", project="P1", regime="direct", repeat=2),
        row(task="a", project="P1", regime="mcp", repeat=1),
        row(task="a", project="P1", regime="mcp", repeat=2),
        row(task="c", project="P2", regime="direct", repeat=1, arm="solver"),
        row(task="c", project="P2", regime="mcp", repeat=1, arm="solver"),
        row(task="d", project="P2", regime="direct", repeat=1, arm="solver"),
    ]
    result = summarize(rows, k=2)
    pairs = {(p["arm"], p["complete"]) for p in result["paired"]}
    assert pairs == {("agent", True), ("solver", False)}
    incomplete = next(p for p in result["paired"] if p["arm"] == "solver")
    assert incomplete["complete"] is False
    assert incomplete["reason"]
    assert incomplete["delta_pass@1"] is None
    assert incomplete["delta"] is None
    assert incomplete["boards"] == []
    assert incomplete["direct_tasks"] == ["c", "d"]
    assert incomplete["mcp_tasks"] == ["c"]


def test_missing_counterpart_regime_produces_no_pair():
    rows = [row(regime="direct", task="a", project="P1")]
    result = summarize(rows, k=1)
    assert len(result["groups"]) == 1
    assert result["paired"] == []


def test_empty_rows_return_empty_native_lists():
    result = summarize([], k=2)
    assert result == {"groups": [], "paired": []}
    assert json.loads(json.dumps(result)) == result


def test_contract_example_is_reproducible():
    path = Path(__file__).with_name("evaluation_rows.json")
    contract = json.loads(path.read_text(encoding="utf-8"))
    data = contract["input"]
    assert summarize(data["rows"], data["k"]) == contract["output"]
