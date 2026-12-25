"""Check solver goals, adaptive search, archived evidence and replay independence."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.cli import main
from copperloop.placement.dataset import TASKS, Goal
from copperloop.placement.runner import load_replay, replay
from copperloop.placement.search import cost, solve_goal

DOCS = Path(__file__).parents[1] / "docs" / "cooperation"


def test_model_gate():
    assert main(["place", "run", "--mode", "hybrid"]) == 2
    assert main(["place", "run", "--mode", "adaptive", "--live"]) == 2


@pytest.mark.parametrize(
    "changed",
    [
        {"scope": "other"},
        {"objective": "force"},
        {"balance_mm": float("nan")},
        {"span_cap_mm": -2},
        {"placements": []},
        {"max_route": 100},
    ],
)
def test_bounded_preferences(changed):
    with pytest.raises(ValueError):
        Goal.model_validate({"objective": "balanced", "scope": "global", **changed})


def test_goals_cannot_relax_host_limits():
    view = dict(
        links=[dict(pin="A", target="B", max_span=1), dict(pin="A", target="C", max_span=1)],
        max_span_delta=0.1,
        max_route_delta=None,
    )
    points = dict(A=(0, 0), B=(1, 0), C=(0, 2))
    loose = Goal(objective="shortest", scope="global", span_cap_mm=10, balance_mm=5)
    assert cost(view, points, loose) == cost(view, points) == (1.9, 3)
    assert cost(view, points, loose.model_copy(update={"objective": "balanced"})) == (1.9, 4)
    assert cost(view, points, loose.model_copy(update={"objective": "minimax"})) == (1.9, 2)


def test_solver_rebuilds_every_pose_from_public_data():
    rows, inputs = load_replay(DOCS / "summary.json")
    assert set(rows) == {"P1", "P2", "P3", "P4", "P5"}
    for key, modes in rows.items():
        assert set(modes) == {"search", "adaptive", "hybrid", "agent"}
        for mode in ("adaptive", "hybrid"):
            history = []
            for a in modes[mode]["attempts"]:
                goal = Goal.model_validate(a["goal"])
                pose = solve_goal(inputs[key]["observation"], goal, history)
                assert pose.model_dump(mode="json") == a["plan"]
                history.append(a)


def test_refinement_and_replay_do_not_trust_recorded_pose(tmp_path):
    rows, inputs = load_replay(DOCS / "summary.json")
    r = rows["P5"]["hybrid"]
    a, b = r["attempts"]
    assert not a["passed"] and b["passed"]
    assert a["probe"]["delta"] == 0.15 and b["probe"]["delta"] == 0
    assert a["goal"]["scope"] == "global" and b["goal"]["scope"] == "refine"
    view = inputs["P5"]["observation"]
    with pytest.raises(ValueError):
        solve_goal(view, Goal.model_validate(b["goal"]), [])

    def submit(folder, plan):
        original = r["attempts"][int(folder.name) - 1]
        assert plan.model_dump(mode="json") == original["plan"]
        return deepcopy(original)

    p = SimpleNamespace(view=view, task=TASKS["P5"], submit=submit)
    assert replay(p, tmp_path, r)["match"]
    changed = deepcopy(r)
    changed["attempts"][1]["plan"]["placements"][0]["x"] += 1
    assert not replay(p, tmp_path, changed)["match"]
    trace = json.loads((DOCS / "hybrid-tools.json").read_bytes())
    assert [
        e["result"]["goal"] for e in trace if e["tool"] == "solve_placement" and "result" in e
    ] == [a["goal"], b["goal"]]
