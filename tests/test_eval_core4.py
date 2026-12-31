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


def _records():
    from pathlib import Path

    root = Path("docs/evaluation/core4")

    def read(name):
        return json.loads((root / name).read_bytes())

    original = read("../controls.json")
    batch = read("interrupted.json")
    return (
        dict(
            plan=read("plan.json"),
            views=original["views"],
            boards=original["boards"],
            kicad=batch["kicad"],
            rows=batch["rows"],
        ),
        batch,
        original,
    )


def test_recorded_core4_decisions_and_interruption():
    from pathlib import Path

    from copperloop.evaluation import audit
    from copperloop.evaluation.breaker import Breaker

    root = Path("docs/evaluation/core4")
    first, second = (json.loads((root / f"preflight-{i}.json").read_bytes()) for i in (1, 2))
    assert not first["eligible"] and first["results"][0]["error"] == "missing_text_http_200"
    assert second["eligible"] and second["required"] == second["passed"] == 4
    assert [row["model"] for row in second["results"]] == list(matrix.CORE4)
    for row in second["results"]:
        assert row["passed"] and row["steps"] == [
            {"tool": "inspect_window", "args": {"area": "both"}},
            {"tool": "propose_route", "args": {}},
        ]
        assert [(t["http"], t["stop"]) for t in row["responses"]] == [(200, "end_turn")] * 2

    archive, batch, original = _records()
    assert archive["plan"] == matrix.calibrated(TASKS, cohort="core4")
    assert archive["kicad"] == original["kicad"]
    rows = archive["rows"]
    for row, reference in zip(rows[:12], original["rows"], strict=True):
        assert dict(row, elapsed_s=0) == dict(reference, elapsed_s=0)
    schedule = list(matrix.schedule(archive["plan"]))
    assert len(schedule) - len(rows) == 142
    breaker = Breaker()
    specs = matrix.registry()
    for index, (row, expected) in enumerate(zip(rows, schedule[: len(rows)], strict=True), 1):
        assert all(row[k] == v for k, v in expected.items())
        view = archive["views"][row["task"]]
        audit.check_row(row, view, specs[row["task"]]["spec"], audit.solve(view))
        reason = breaker.observe(row)
        if index < len(rows):
            assert not reason
        else:
            assert reason == "consecutive_model_failure"
            assert batch["breaker"] == dict(session=index, reason=reason)
    assert [(r["session"], r["stop"]) for r in batch["transport"]] == [
        (13, "max_tokens"),
        (14, "end_turn"),
        (14, "max_tokens"),
    ]
    for r in batch["transport"]:
        assert r["http"] == 200 and r["model"] == rows[r["session"] - 1]["model"]
        if r["stop"] == "max_tokens":
            assert r["reported"][1] == archive["plan"]["limits"]["output_per_request"]
    assert all(row["status"] == "runtime_error" and not row["submissions"] for row in rows[12:])


def test_replay_core4_prefix_when_inputs_are_available():
    import shutil

    import pytest

    from copperloop.evaluation import audit
    from copperloop.real.sources import DEFAULT_CACHE

    if not shutil.which("kicad-cli") or not all(
        (DEFAULT_CACHE / r["spec"]["project"]).exists() for r in matrix.registry().values()
    ):
        pytest.skip("needs KiCad and pinned evaluation inputs")
    archive, _, _ = _records()
    assert audit.replay(archive, DEFAULT_CACHE) == 5
