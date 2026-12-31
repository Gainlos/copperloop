"""Offline tests for model-specific breaker coverage accounting."""

import json

import pytest

from copperloop.evaluation import matrix, metrics
from copperloop.evaluation.coverage import coverage

TASKS = ["E14", "H1", "H2"]


def _plan():
    base = matrix.calibrated(TASKS, cohort="core4")
    return {
        **base,
        "protocol": "copperloop-eval-0.9.2",
        "limits": {**base["limits"], "output_per_request": 20000},
    }


def _row(
    item,
    *,
    status="passed",
    attempts=None,
    input_tokens=100,
    output_tokens=50,
    elapsed_s=1.5,
    runtime=None,
):
    if attempts is None:
        attempts = [{"passed": True, "outcome": "passed"}] if status == "passed" else []
    return {
        **item,
        "status": status,
        "runtime": runtime,
        "attempts": attempts,
        "submissions": len(attempts),
        "events": [],
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "elapsed_s": elapsed_s,
    }


def test_full_092_plan_matches_metrics_summarize():
    plan = _plan()
    scheduled = list(matrix.schedule(plan))
    rows = [_row(item, input_tokens=10, output_tokens=5, elapsed_s=0.5) for item in scheduled]

    result = coverage(plan, rows)
    assert result["protocol"] == "copperloop-eval-0.9.2"
    assert result["k"] == 3
    assert result["overview"] == {
        "planned": 156,
        "observed": 156,
        "remaining": 0,
        "complete": True,
        "passed": 156,
        "runtime_errors": 0,
        "budget_exhausted": 0,
        "budget_exhausted_no_submissions": 0,
        "submissions": 156,
        "submitted_sessions": 156,
        "input_tokens": 1560,
        "output_tokens": 780,
        "total_tokens": 2340,
        "elapsed_s": pytest.approx(78.0),
        "eligible_sessions": 156,
        "excluded_sessions": 0,
        "matched": True,
    }
    assert result["controls"]["complete_tasks"] == TASKS
    assert all(m["complete"] and m["complete_tasks"] == TASKS for m in result["models"])
    assert result["splits"]["development"]["complete"] is True
    assert result["splits"]["development"]["matched"] is True
    assert result["splits"]["holdout"]["complete"] is True
    assert result["splits"]["holdout"]["matched"] is True
    assert result["statistics"] == metrics.summarize(rows, k=3)
    assert json.loads(json.dumps(result)) == result


def test_breaker_holes_accounting_isolation_and_no_raw_errors():
    plan = _plan()
    scheduled = list(matrix.schedule(plan))
    secret = "sk-live-RAW-SECRET-DO-NOT-LEAK"
    qwen_h2_seen = 0
    glm_e14_seen = 0
    rows = []
    eligible = []

    for item in scheduled:
        arm, model, task = item["arm"], item["model"], item["task"]
        if arm in plan["controls"]:
            r = _row(item, input_tokens=0, output_tokens=0, elapsed_s=0.25)
            rows.append(r)
            eligible.append(r)
        elif model == "deepseek-flash":
            r = _row(item, input_tokens=200, output_tokens=100, elapsed_s=2.0)
            rows.append(r)
            eligible.append(r)
        elif model == "qwen4-max":
            if task in ("E14", "H1"):
                r = _row(item, input_tokens=300, output_tokens=150, elapsed_s=3.0)
                rows.append(r)
                eligible.append(r)
            elif qwen_h2_seen < 4:
                qwen_h2_seen += 1
                if qwen_h2_seen == 1:
                    r = _row(
                        item,
                        status="runtime_error",
                        runtime=f"HTTP 500 {secret}",
                        input_tokens=40,
                        output_tokens=10,
                        elapsed_s=1.0,
                    )
                elif qwen_h2_seen == 2:
                    r = _row(
                        item,
                        status="budget_exhausted",
                        attempts=[],
                        input_tokens=50,
                        output_tokens=20,
                        elapsed_s=2.0,
                    )
                elif qwen_h2_seen == 3:
                    r = _row(
                        item,
                        status="budget_exhausted",
                        attempts=[{"passed": False, "outcome": "projection"}],
                        input_tokens=60,
                        output_tokens=30,
                        elapsed_s=3.0,
                    )
                else:
                    r = _row(
                        item,
                        status="passed",
                        attempts=[
                            {"passed": False, "outcome": "topology"},
                            {"passed": True, "outcome": "passed"},
                        ],
                        input_tokens=70,
                        output_tokens=40,
                        elapsed_s=4.0,
                    )
                rows.append(r)
        elif model == "glm-5.4" and task == "E14" and glm_e14_seen < 2:
            glm_e14_seen += 1
            rows.append(
                _row(
                    item,
                    status="runtime_error",
                    runtime=f"Timeout {secret}",
                    input_tokens=10,
                    output_tokens=5,
                    elapsed_s=0.5,
                )
            )

    result = coverage(plan, rows)
    assert secret not in json.dumps(result)

    by_model = {m["model"]: m for m in result["models"]}
    qwen = by_model["qwen4-max"]
    assert qwen["planned"] == 36
    assert qwen["observed"] == 28
    assert qwen["remaining"] == 8
    assert qwen["complete"] is False
    assert qwen["passed"] == 25
    assert qwen["runtime_errors"] == 1
    assert qwen["budget_exhausted"] == 2
    assert qwen["budget_exhausted_no_submissions"] == 1
    assert qwen["submissions"] == 24 + 0 + 0 + 1 + 2
    assert qwen["submitted_sessions"] == 24 + 0 + 0 + 1 + 1
    assert qwen["input_tokens"] == 24 * 300 + 40 + 50 + 60 + 70
    assert qwen["output_tokens"] == 24 * 150 + 10 + 20 + 30 + 40
    assert qwen["total_tokens"] == qwen["input_tokens"] + qwen["output_tokens"]
    assert qwen["elapsed_s"] == pytest.approx(24 * 3.0 + 10.0)
    assert qwen["complete_tasks"] == ["E14", "H1"]
    assert qwen["incomplete_tasks"] == ["H2"]
    assert qwen["splits"]["development"]["complete"] is True
    assert qwen["splits"]["holdout"]["complete"] is False
    assert qwen["splits"]["holdout"]["complete_tasks"] == ["H1"]
    assert qwen["splits"]["holdout"]["incomplete_tasks"] == ["H2"]

    # Unrun model has remaining=36 and zero failures.
    minimax = by_model["MiniMax/MiniMax-M4"]
    assert minimax["planned"] == 36
    assert minimax["observed"] == 0
    assert minimax["remaining"] == 36
    assert minimax["runtime_errors"] == 0
    assert minimax["budget_exhausted"] == 0
    assert minimax["budget_exhausted_no_submissions"] == 0
    assert minimax["eligible_sessions"] == 0

    assert result["overview"]["planned"] == 156
    assert result["overview"]["observed"] == len(rows)
    assert result["overview"]["remaining"] == 156 - len(rows)
    assert result["overview"]["eligible_sessions"] == len(eligible)
    assert result["overview"]["excluded_sessions"] == len(rows) - len(eligible)
    assert result["overview"]["matched"] is False
    assert result["splits"]["development"]["matched"] is False
    assert result["splits"]["development"]["incomplete_models"] == ["glm-5.4", "MiniMax/MiniMax-M4"]
    assert result["splits"]["holdout"]["matched"] is False
    assert result["splits"]["holdout"]["incomplete_models"] == [
        "qwen4-max",
        "glm-5.4",
        "MiniMax/MiniMax-M4",
    ]
    assert result["statistics"] == metrics.summarize(eligible, k=3)
    summarized_models = {g["model"] for g in result["statistics"]["groups"]}
    assert summarized_models == {"naive", "solver", "deepseek-flash", "qwen4-max"}


def test_partial_controls_excluded_from_statistics():
    plan = _plan()
    controls = [i for i in matrix.schedule(plan) if i["arm"] in plan["controls"]]
    # Drop 1 of 4 control sessions on E14; keep all 4 on H1 and H2.
    kept = [
        i
        for i in controls
        if not (i["task"] == "E14" and i["arm"] == "solver" and i["regime"] == "mcp")
    ]
    rows = [_row(i, input_tokens=0, output_tokens=0, elapsed_s=0.1) for i in kept]

    result = coverage(plan, rows)
    assert result["controls"]["planned"] == 12
    assert result["controls"]["observed"] == 11
    assert result["controls"]["remaining"] == 1
    assert result["controls"]["complete_tasks"] == ["H1", "H2"]
    assert result["controls"]["incomplete_tasks"] == ["E14"]
    assert result["controls"]["eligible_sessions"] == 8
    eligible = [r for r in rows if r["task"] in ("H1", "H2")]
    assert result["statistics"] == metrics.summarize(eligible, k=3)


def test_rejects_duplicate_unexpected_and_invalid_rows():
    plan = _plan()
    first = next(matrix.schedule(plan))
    valid = _row(first, input_tokens=0, output_tokens=0)

    with pytest.raises(ValueError, match="duplicate"):
        coverage(plan, [valid, dict(valid)])

    unexpected_model = dict(valid, model="unknown-model")
    with pytest.raises(ValueError, match="Unexpected session identity"):
        coverage(plan, [unexpected_model])

    unexpected_task = dict(valid, task="E99")
    with pytest.raises(ValueError, match="Unexpected session identity"):
        coverage(plan, [unexpected_task])

    bad_status = _row(first, status="passed", attempts=[])
    with pytest.raises(ValueError, match="passed status"):
        coverage(plan, [bad_status])
