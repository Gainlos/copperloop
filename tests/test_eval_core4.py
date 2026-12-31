"""Offline checks for the core4 calibrated cohort without RedAtlas."""

import json

from copperloop.cli import main
from copperloop.evaluation import matrix

REDATLAS = "RedAtlas1.2-27B-Instruct"
TASKS = ["E14", "H1", "H2"]


def test_core4_plan_and_cli_match_with_full_default_unchanged(tmp_path):
    core = matrix.calibrated(TASKS, cohort="core4")
    full = matrix.calibrated(TASKS)
    base = matrix.design(TASKS, live=False)

    assert core["protocol"] == full["protocol"] == "copperloop-eval-0.9.1"
    assert core["cohort"] == "core4"
    assert "cohort" not in full
    assert core["models"] == [m for m in full["models"] if m["model"] != REDATLAS]
    assert [m["model"] for m in core["models"]] == list(matrix.MODELS[:4])
    assert [m["model"] for m in full["models"]] == list(matrix.MODELS)
    assert core["limits"] == full["limits"] == {**base["limits"], "output_per_request": 6000}
    for key in ("tasks", "k", "source", "regimes", "controls", "arms"):
        assert core[key] == full[key] == base[key]

    out = tmp_path / "core4"
    assert main(["eval", "plan", "--live", "--cohort", "core4", "--out", str(out)]) == 0
    assert json.loads((out / "plan.json").read_bytes()) == core


def test_core4_schedule_keeps_repeats_and_budgets_without_redatlas():
    core = matrix.calibrated(TASKS, cohort="core4")
    full = matrix.calibrated(TASKS)
    rows = list(matrix.schedule(core))
    controls = [row for row in rows if row["arm"] in core["controls"]]
    live = [row for row in rows if row["arm"] in core["arms"]]
    models = [m["model"] for m in core["models"]]

    assert len(controls) == 12
    assert len(live) == 144
    assert len(rows) == 156
    assert {row["task"] for row in rows} == set(TASKS)
    assert core["k"] == full["k"] == 3
    assert core["limits"] == full["limits"]
    assert REDATLAS not in models and all(row["model"] != REDATLAS for row in rows)
    assert {row["model"] for row in live} == set(models)
    assert {row["repeat"] for row in live} == {1, 2, 3}

    expected = {
        (repeat, arm, task, model, regime)
        for repeat in range(1, core["k"] + 1)
        for arm in core["arms"]
        for task in core["tasks"]
        for model in models
        for regime in core["regimes"]
    }
    actual = [(row["repeat"], row["arm"], row["task"], row["model"], row["regime"]) for row in live]
    assert len(actual) == len(set(actual)) == 144
    assert set(actual) == expected
    for row in controls:
        assert row["provider"] == row["api_protocol"] == "local"
        assert row["model"] == row["arm"] and row["reasoning_effort"] == "none"
        assert row["repeat"] == 1
