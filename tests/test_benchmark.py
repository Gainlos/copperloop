"""Dataset, scoring, metrics and control semantics without KiCad or a model key."""

import json
from collections import Counter

import pytest

from copperloop.benchmark.dataset import DATASET, Dataset, load, materialize
from copperloop.benchmark.metrics import aggregate, result_row
from copperloop.benchmark.report import render
from copperloop.board import Pour, child, children, read_board
from copperloop.cli import SAMPLE, main
from copperloop.experiment import Task, measure
from copperloop.scoring import PHYSICAL_CHECKS, Rubric


def test_dataset_contract_and_blind_pairs():
    data = load()
    assert Counter(c.category for c in data.cases) == {
        "fixed": 3,
        "choice": 4,
        "search": 8,
        "control": 3,
    }
    assert sum(len(c.task().plans) for c in data.cases) == 63
    for group in [["cl-04", "cl-05"], ["cl-09", "cl-10"], ["cl-17", "cl-18"]]:
        front, back = data.select(group)
        assert front.task() == back.task()
        assert front.prompt() == back.prompt()
        assert front.layout != back.layout
    for case in data.cases:
        assert case.task(single=True).max_attempts == 1
        assert case.task(single=True).plans == case.task().plans
        prompt = case.prompt() + case.task().model_dump_json()
        assert "solution_indices" not in prompt and case.id not in prompt
        assert "control" not in prompt and case.layout not in prompt


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "../bad"},
        {"layout": "unknown"},
        {"clearances": [0.01]},
        {"attempts": 0},
        {"layers": ["B.Cu", "B.Cu"]},
        {"solution_indices": [2]},
        {"mininum": 12},
        {"rubric": {"preference": 10, "preferred_layer": "B.Cu", "progress": 40, "threshold": 50}},
        {"solution_indices": [], "clearances": [0.3, 0.4]},
    ],
)
def test_reject_malformed_cases(changes):
    raw = json.loads(DATASET.read_bytes())
    raw["cases"][0].update(changes)
    with pytest.raises(ValueError):
        Dataset.model_validate_json(json.dumps(raw))


def test_unique_ids_and_selection(capsys):
    raw = json.loads(DATASET.read_bytes())
    raw["cases"][0]["id"] = raw["cases"][1]["id"]
    with pytest.raises(ValueError, match="Duplicate"):
        Dataset.model_validate_json(json.dumps(raw))
    assert main(["bench", "list", "--case", "cl-02"]) == 0
    message = capsys.readouterr().out
    assert "cl-02" in message and "cl-01" not in message
    assert main(["bench", "list", "--case", "typo"]) == 2
    with pytest.raises(ValueError, match="Duplicate"):
        load().select(["cl-01", "cl-01"])


def test_layouts_are_reproducible_and_preserve_fixture(tmp_path):
    original = SAMPLE.read_bytes()
    boards = set()
    for case in load().cases:
        path = tmp_path / case.id
        materialize(case.layout, path)
        with pytest.raises(FileExistsError):
            materialize(case.layout, path)
        boards.add(path.read_bytes())
    assert len(boards) == 7
    assert original == SAMPLE.read_bytes()
    for case, side in [("cl-04", "F.Cu"), ("cl-05", "B.Cu")]:
        segments = children(read_board(tmp_path / case), "segment")
        assert len(segments) == 30 and all(child(s, "layer")[1] == side for s in segments)


def evidence(coverage, *, target=90):
    return {
        "checks": {**dict.fromkeys(PHYSICAL_CHECKS, True), "minimum_coverage": coverage >= target},
        "coverage_raw_pct": coverage,
    }


@pytest.mark.parametrize("key", PHYSICAL_CHECKS)
def test_failed_physical_check_cancels_score(key):
    grade = evidence(100)
    grade["checks"][key] = False
    points = Rubric().points(grade, Pour(), 90)
    assert points["score"] == 0 and not any(points["points"].values())


def test_score_progress_threshold_and_soft_preference():
    assert Rubric().points(evidence(45), Pour(), 90)["score"] == 25
    assert Rubric().points(evidence(89.999999), Pour(), 90)["points"]["threshold"] == 0
    assert Rubric().points(evidence(90), Pour(), 90)["score"] == 100
    rubric = Rubric(preferred_layer="B.Cu", progress=40, threshold=50, preference=10)
    assert rubric.points(evidence(95), Pour(), 90)["score"] == 90
    assert rubric.points(evidence(95), Pour(layer="B.Cu"), 90)["score"] == 100
    assert rubric.points(evidence(45), Pour(layer="B.Cu"), 90)["score"] == 20
    with pytest.raises(ValueError, match="100"):
        Rubric(progress=80)
    with pytest.raises(ValueError, match="preference"):
        Rubric(preferred_layer="F.Cu")


def test_unauthorized_choice_rejected_before_refill(bare):
    with pytest.raises(ValueError, match="unauthorized"):
        measure(bare, bare, Pour(layer="B.Cu"), Task(plans=(Pour(),)))
    with pytest.raises(ValueError, match="Duplicate"):
        Task(plans=(Pour(), Pour()))


def simulated(case, passed):
    return {
        "attempts": [
            {
                "grade": {
                    "passed": ok,
                    "score": 100 if ok else 30,
                    "coverage_pct": 97 if ok else 45,
                },
                "plan": case.task().plans[i].model_dump(),
                "failed_checks": [] if ok else ["minimum_coverage"],
            }
            for i, ok in enumerate(passed)
        ],
        "usage": None,
    }


def test_controls_dont_raise_success_or_recovery():
    a, b, c, control, d = load().select(["cl-01", "cl-04", "cl-09", "cl-12", "cl-11"])
    rows = [
        result_row(a, 1, simulated(a, [True])),
        result_row(b, 2, simulated(b, [False, True])),
        result_row(c, 2, simulated(c, [False, False])),
        result_row(control, 4, simulated(control, [False] * 4)),
        result_row(d, 3, None, error="TimeoutError"),
    ]
    metrics = aggregate(rows)
    assert metrics["tasks"] == 4 and metrics["success_pct"] == 50
    assert metrics["mean_score"] == 57.5 and metrics["errors"] == 1
    assert metrics["first_pass_pct"] == 25 and metrics["recovery_pct"] == 50
    assert metrics["controls"] == metrics["exhausted"] == 1
    assert aggregate(rows[3:4])["success_pct"] is None
    assert aggregate([result_row(b, 1, simulated(b, [False]))])["recovery_pct"] is None


def test_controls_require_exhaustive_valid_evidence():
    (case,) = load().select(["cl-12"])
    assert result_row(case, 1, simulated(case, [False]))["status"] == "inconclusive"
    assert result_row(case, 1, simulated(case, [True]))["status"] == "unexpected_pass"
    repeated = simulated(case, [False] * 4)
    repeated["attempts"][2] = repeated["attempts"][0]
    assert result_row(case, 4, repeated)["status"] == "inconclusive"
    invalid = simulated(case, [False] * 4)
    invalid["attempts"][1]["failed_checks"] = ["drc_clean"]
    assert result_row(case, 4, invalid)["status"] == "inconclusive"


def test_error_report_escapes_model_and_omits_dead_links(tmp_path):
    case = load().cases[0]
    rows = [result_row(case, 1, None, error="TimeoutError")]
    render(
        tmp_path,
        {
            "dataset": "v1",
            "strategy": "feedback",
            "planner": "<script>alert(1)</script>",
            "kicad": "10.0.8",
            "metrics": aggregate(rows),
            "cases": rows,
        },
    )
    html = (tmp_path / "index.html").read_text()
    assert "<script>" not in html and "cl-01/report.html" not in html
    assert "TimeoutError" in html


def test_run_continues_after_error_and_does_not_log_sensitive_values(tmp_path, monkeypatch):
    from copperloop.benchmark import runner

    monkeypatch.setattr(runner, "kicad_version", lambda: "10.0.8")
    calls = []

    def trial(folder, prompt, task, model, planner, version, *, confirm):
        calls.append(folder.name)
        assert confirm is None
        if folder.name == "cl-01":
            raise TimeoutError("private endpoint details")
        return simulated(load().cases[1], [True])

    monkeypatch.setattr(runner, "run_trial", trial)
    assert main(["bench", "run", "--out", str(tmp_path), "--case", "cl-01", "--case", "cl-02"]) == 2
    assert calls == ["cl-01", "cl-02"]
    (root,) = tmp_path.iterdir()
    result = (root / "summary.json").read_text()
    assert "private endpoint details" not in result
    assert json.loads(result)["metrics"]["mean_score"] == 50


def test_no_credentials_used_for_baseline(tmp_path, monkeypatch):
    from copperloop.benchmark import runner

    monkeypatch.setattr(runner, "kicad_version", lambda: "10.0.8")
    assert main(["bench", "run", "--out", str(tmp_path), "--dsh"]) == 2
    assert not list(tmp_path.iterdir())


def test_density_policy_uses_only_observations_and_legal_actions():
    from copperloop.agent import density_choice

    inspection = {"non_ground_track_area_estimate_mm2": {"F.Cu": 50, "B.Cu": 10}}
    front = Pour(layer="F.Cu", clearance_mm=0.2)
    back = Pour(layer="B.Cu", clearance_mm=0.2)
    assert density_choice([front, back], inspection, None) == back
    assert density_choice([front, back], inspection, "F.Cu") == front
    assert density_choice([front, Pour(layer="B.Cu")], inspection, None) == front
    inspection["non_ground_track_area_estimate_mm2"]["B.Cu"] = 50
    assert density_choice([front, back], inspection, None) == front


def test_single_and_feedback_keep_same_plan_space(tmp_path, monkeypatch):
    from copperloop.benchmark import runner

    monkeypatch.setattr(runner, "kicad_version", lambda: "10.0.8")
    monkeypatch.setattr(runner, "live_model", lambda *a, **kw: "test-only")
    tasks = []

    def fake_trial(folder, prompt, task, model, planner, version, *, confirm):
        tasks.append(task)
        return simulated(load().select(["cl-17"])[0], [False])

    monkeypatch.setattr(runner, "run_trial", fake_trial)
    for strategy in ("single", "feedback"):
        assert (
            main(
                ["bench", "run", "--strategy", strategy, "--case", "cl-17", "--out", str(tmp_path)]
            )
            == 0
        )
    assert [t.max_attempts for t in tasks] == [1, 3]
    assert tasks[0].plans == tasks[1].plans
