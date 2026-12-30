"""v0.8.1 submission statistics and deterministic physical calibration baselines."""

import asyncio
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest
from shapely import LineString, box

from copperloop.return_path import study
from copperloop.return_path.agent import Plan, observation
from copperloop.return_path.audit import audit, statistics
from copperloop.return_path.calibration import calibrate, check_calibration, grid
from copperloop.return_path.fixtures import CASES, ENDS, controls

DOC = Path(__file__).resolve().parents[1] / "docs/return-path"
PHYSICAL = pytest.mark.skipif(not shutil.which("kicad-cli"), reason="requires KiCad 10 CLI")


def saved_summary():
    return json.loads((DOC / "summary.json").read_bytes())


def run_mock(tmp_path, key, answers):
    """Run study.run with scripted answers; Exceptions are raised by propose."""
    index = 0

    async def fake(*_):
        nonlocal index
        answer = answers[index]
        index += 1
        if isinstance(answer, Exception):
            raise answer
        return answer, dict(requests=1, input_tokens=1, output_tokens=1, elapsed_s=0.1)

    old = study.propose
    study.propose = fake
    try:
        return asyncio.run(study.run(tmp_path, [key], object(), "mock-only"))
    finally:
        study.propose = old


def points(waypoints):
    return Plan(waypoints=[dict(x=x, y=y) for x, y in waypoints]).points()


def primary_total(total):
    keys = ("topology", "base_failed", "no_ground", "projection", "margin_only", "passed")
    return sum(total[k] for k in keys)


def test_statistics_on_frozen_summary_and_grid_geometry():
    data = saved_summary()
    stats = json.loads((DOC / "statistics.json").read_bytes())
    assert audit(data) == stats
    result = statistics(data)
    assert "failures" not in result["agent"]
    assert result["agent"]["task_failures"] == 0
    assert result["agent"]["runtime_failures"] == 0
    assert result["agent"]["budget_exhausted"] == 0
    assert result["controls"]["projection"] == 7
    assert result["controls"]["margin_only"] == 1
    assert result["agent"]["submissions"]["passed"] == 8
    assert primary_total(result["controls"]) == 16
    assert primary_total(result["agent"]["submissions"]) == 8
    offline = deepcopy(data)
    offline["model"] = None
    for case in offline["cases"].values():
        case["attempts"] = []
        case["failure"] = None
    assert statistics(offline)["agent"] is None

    for case in CASES.values():
        obs = observation(case)
        pts = grid(obs)
        assert pts is not None
        assert pts[0] == obs["pads"][0] and pts[-1] == obs["pads"][1]
        assert len(pts) <= 18
        assert all(pts[i + 1][0] > pts[i][0] for i in range(len(pts) - 1))
        assert all(obs["window"][1] <= y <= obs["window"][3] for _, y in pts), (
            "grid leaves the route window"
        )
        assert LineString(pts).length <= obs["limit_mm"]
        allowed = box(*obs["reference_bounds"]).buffer(-obs["required_radius_mm"])
        holes = [box(*coords) for coords in obs["voids"]]
        for a, b in zip(pts, pts[1:], strict=False):
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            assert dx == 0 or dy == 0 or dx == dy
            segment = LineString([a, b])
            assert allowed.covers(segment)
            assert all(segment.distance(hole) >= obs["required_radius_mm"] for hole in holes)


def test_calibrate_requires_full_case_set_and_first_success():
    data = saved_summary()
    partial = deepcopy(data)
    partial["cases"].pop("R08")
    with pytest.raises(ValueError):
        calibrate(Path("unused"), partial)
    stopped = deepcopy(data)
    stopped["cases"]["R08"].update(attempts=[], failure="TimeoutError")
    with pytest.raises(ValueError):
        calibrate(Path("unused"), stopped)


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    if not shutil.which("kicad-cli"):
        pytest.skip("requires KiCad 10 CLI")
    root = tmp_path_factory.mktemp("calibration")
    data = saved_summary()
    return root, data, calibrate(root, data)


@pytest.mark.parametrize(
    "change",
    ["verdict", "points", "metric", "plane", "summary", "usage", "data_version"],
)
@PHYSICAL
def test_calibration_physical_and_offline_tamper_rejection(baseline, change):
    root, data, result = baseline
    assert json.loads(json.dumps(result)) == result
    assert check_calibration(deepcopy(result), data) == result
    assert (root / "R01" / "straight" / "submission.kicad_pcb").exists()
    assert (root / "R08" / "grid" / "trial.json").exists()
    assert (root / "R05" / "archived_model" / "after.kicad_pcb").exists()
    assert result["policies"]["straight"]["n"] == 8
    assert result["policies"]["grid"]["passed"] == 8
    assert result["policies"]["archived_model"]["passed"] == 8

    changed = deepcopy(result)
    checked = data
    trial = changed["cases"]["R01"]["trials"]["straight"]
    if change == "verdict":
        trial["passed"] = not trial["passed"]
    elif change == "points":
        trial["proposed"][1][1] += 1
    elif change == "metric":
        trial["metrics"]["length_mm"] += 0.1
    elif change == "plane":
        changed["cases"]["R01"]["plane"] = []
    elif change == "summary":
        changed["policies"]["grid"]["passed"] -= 1
    elif change == "usage":
        changed["cases"]["R01"]["usage"]["requests"] += 1
    elif change == "data_version":
        checked = deepcopy(data)
        checked["kicad"] = "10.0.9"
    with pytest.raises(ValueError):
        check_calibration(changed, checked)


@PHYSICAL
def test_r06_self_crossing_four_times_is_unmeasurable(tmp_path):
    crossing = points([(110, 95), (109, 94), (109, 96), (111, 96), (112, 95)])
    data = run_mock(tmp_path, "R06", [crossing] * 4)
    assert len(data["cases"]["R06"]["attempts"]) == 4
    assert all(t["metrics"] is None for t in data["cases"]["R06"]["attempts"])
    legacy = audit(data)
    assert legacy["agent"]["final"] == 0 and legacy["agent"]["failures"] == 0
    assert legacy["agent"]["submissions"]["unreferenced"] == 0
    stats = statistics(data)
    submissions = stats["agent"]["submissions"]
    assert submissions["n"] == 4
    assert submissions["unmeasurable"] == 4
    assert submissions["topology"] == 4
    assert submissions["unreferenced"] == 0
    assert submissions["passed"] == 0
    assert primary_total(submissions) == 4
    assert stats["agent"]["task_failures"] == 1
    assert stats["agent"]["runtime_failures"] == 0
    assert stats["agent"]["budget_exhausted"] == 1
    assert "failures" not in stats["agent"]


@PHYSICAL
def test_r01_straight_four_times_counts_projection_gaps(tmp_path):
    straight = points([])
    assert straight == [list(ENDS[0]), list(ENDS[1])]
    data = run_mock(tmp_path, "R01", [straight] * 4)
    assert len(data["cases"]["R01"]["attempts"]) == 4
    assert all(t["metrics"] is not None for t in data["cases"]["R01"]["attempts"])
    legacy = audit(data)
    assert legacy["agent"]["submissions"]["unreferenced"] == 4
    stats = statistics(data)
    submissions = stats["agent"]["submissions"]
    assert submissions["n"] == 4
    assert submissions["unmeasurable"] == 0
    assert submissions["topology"] == 0
    assert submissions["projection"] == 4
    assert submissions["margin_only"] == 0
    assert submissions["unreferenced"] == 4
    assert primary_total(submissions) == 4
    assert stats["agent"]["task_failures"] == 1
    assert stats["agent"]["runtime_failures"] == 0
    assert stats["agent"]["budget_exhausted"] == 1


@PHYSICAL
def test_session_failure_after_one_and_successful_first_attempt(tmp_path):
    straight = points([])
    data = run_mock(tmp_path, "R01", [straight, TimeoutError("stopped")])
    legacy = audit(data)
    assert legacy["agent"]["failures"] == 1 and legacy["agent"]["final"] == 0
    stats = statistics(data)
    assert stats["agent"]["task_failures"] == 1
    assert stats["agent"]["runtime_failures"] == 1
    assert stats["agent"]["budget_exhausted"] == 0
    assert stats["agent"]["submissions"]["n"] == 1
    assert stats["agent"]["submissions"]["projection"] == 1
    assert stats["agent"]["submissions"]["unreferenced"] == 1

    south = list(controls())[1][1]
    good = run_mock(tmp_path / "ok", "R01", [south])
    assert len(good["cases"]["R01"]["attempts"]) == 1
    assert good["cases"]["R01"]["failure"] is None
    assert good["cases"]["R01"]["attempts"][0]["passed"] is True
    legacy = audit(good)
    assert legacy["agent"]["first"] == legacy["agent"]["final"] == 1
    assert legacy["agent"]["failures"] == 0
    stats = statistics(good)
    assert stats["agent"]["task_failures"] == 0
    assert stats["agent"]["runtime_failures"] == 0
    assert stats["agent"]["budget_exhausted"] == 0
    submissions = stats["agent"]["submissions"]
    assert submissions["passed"] == 1 and submissions["unmeasurable"] == 0
    assert submissions["unreferenced"] == 0
    assert primary_total(submissions) == 1


def test_offline_calibration_cli(tmp_path, monkeypatch):
    from copperloop.cli import main

    monkeypatch.setenv("PATH", "")
    folder = DOC / "calibration"
    saved = folder / "result.json"
    manifest = json.loads((folder / "plan.json").read_bytes())
    source = DOC / "summary.json"
    args = ["return-path", "calibrate", str(source), "--check", str(saved), "--out", str(tmp_path)]
    assert main(args) == 0
    (run,) = tmp_path.glob("bench-*")
    result = json.loads((run / "calibration.json").read_bytes())
    assert result == json.loads(saved.read_bytes())
    assert result["protocol"] == manifest["protocol"]
    assert result["policies"]["straight"]["passed"] == 1
    assert "__CALIBRATION__" not in (run / "index.html").read_text()
    other = tmp_path / "subset.json"
    other.write_text("{}")
    args[2] = str(other)
    assert main(args) == 2
