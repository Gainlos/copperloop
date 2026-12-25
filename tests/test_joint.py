"""Joint search, fixed grading order and measured multi-terminal routing."""

import json
import shutil
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError
from shapely import Polygon, union_all

from copperloop.cli import main
from copperloop.placement.controller import MODES, joint_feedback, rule_goal
from copperloop.placement.dataset import JOINT, JointGoal, Plan
from copperloop.placement.joint import lattice, placement_order, rank
from copperloop.placement.runner import load_replay
from copperloop.placement.search import choices, cost, plans, solve_goal
from copperloop.real.sources import DEFAULT_CACHE, SOURCES
from copperloop.routing.search import Policy

DOCS = Path(__file__).parents[1] / "docs" / "joint"


@pytest.fixture(scope="module")
def evidence():
    return load_replay(DOCS / "summary.json")


def test_joint_tasks_and_control_trees(evidence):
    rows, inputs = evidence
    assert set(rows) == set(JOINT) == {"P6", "P7", "P8", "P9"}
    for k, (parts, pairs, nets, joins) in {
        "P6": (3, 4, 2, 4),
        "P7": (5, 6, 4, 8),
        "P8": (8, 10, 6, 12),
        "P9": (10, 13, 7, 13),
    }.items():
        item = inputs[k]
        assert set(rows[k]) == set(MODES)
        assert item["initial"]["legal"] and not item["initial"]["passed"]
        view = item["observation"]
        assert len(view["moving"]) == parts and "U1" not in view["moving"]
        assert len(view["links"]) == pairs
        ref = item["reference"]
        assert ref["passed"] and ref["score"] == 100
        probe = ref["probe"]
        assert len(probe["nets"]) == nets
        assert ref["opens"] - probe["opens"] == joins
        assert probe["total"] == round(sum(n["length_mm"] for n in probe["nets"].values()), 6)
        for name in probe["nets"]:
            assert len({link["max_route"] for link in view["links"] if link["net"] == name}) == 1


def test_exact_movable_set_and_terminal_bounds():
    p = JOINT["P9"].initial()
    p.check(JOINT["P9"])
    with pytest.raises(ValidationError):
        Plan(placements=[*p.placements, p.placements[0]])
    for bad in [p.placements[:-1], [*p.placements[:-1], p.placements[0]]]:
        with pytest.raises(ValueError, match="exactly once"):
            Plan(placements=bad).check(JOINT["P9"])
    switch = ["U1.6", "C4.1", "D2.1", "L1.1"]
    assert Policy(order=switch).order == switch
    with pytest.raises(ValidationError):
        Policy(order=[*switch, "R1.1"])


def test_only_anchored_parts_are_placed(evidence):
    view = evidence[1]["P9"]["observation"]
    goal = JointGoal(scope="global", objective="balanced", first=["R5", "R4", "R3", "FB1"])
    assert placement_order(view, "search", goal)[:4] == ["R3", "R4", "R5", "FB1"]
    with pytest.raises(ValueError, match="fixed terminal"):
        placement_order({**view, "fixed_pins": {}}, "search", goal)
    with pytest.raises(ValueError, match="refinement"):
        solve_goal(view, goal.model_copy(update={"scope": "refine"}), [])


@pytest.mark.parametrize("objective", ["shortest", "balanced", "minimax"])
def test_vector_cost_matches_scalar_with_shared_pads(evidence, objective):
    view = evidence[1]["P6"]["observation"]
    goal = JointGoal(scope="global", objective=objective, span_cap_mm=2.2, balance_mm=0.3)
    points = view["fixed_pins"] | {"C4.1": (66, 68), "C4.2": (67, 68), "D2.1": (63, 70)}
    xs = np.array([63.0, 64.25, 65.75])
    ys = np.array([70.5, 71.25, 73.0])
    vector = rank(view, points | {"L1.1": (xs, ys)}, goal)
    for i in range(len(xs)):
        expected = cost(view, points | {"L1.1": (xs[i], ys[i])}, goal)
        assert tuple(round(v[i], 6) for v in vector) == expected


def test_grid_and_refinement(evidence):
    view = evidence[1]["P6"]["observation"]
    fixed = union_all([Polygon(o["outline"]) for o in view["obstacles"]])
    size = view["moving"]["L1"]["size"]
    table = lattice(view["window"], size, fixed)
    assert list(map(tuple, table[:3].T)) == [(p.x, p.y, p.angle) for p, _, _ in choices(view, "L1")]
    start = plans(view, "search")[0]
    goal = JointGoal(scope="refine", objective="shortest")
    refined = solve_goal(view, goal, [{"plan": start.model_dump()}])
    assert start != refined
    for a, b in zip(start.placements, refined.placements, strict=True):
        assert (a.ref, a.angle) == (b.ref, b.angle)
        assert max(abs(a.x - b.x), abs(a.y - b.y)) <= 0.25


@pytest.mark.parametrize("mode", ["adaptive", "hybrid"])
def test_cooperative_search_rebuilds_from_goals(evidence, mode):
    rows, inputs = evidence
    for k in JOINT:
        view = inputs[k]["observation"]
        history = []
        for a in rows[k][mode]["attempts"]:
            goal = JointGoal.model_validate(a["goal"])
            assert placement_order(view, "search", goal) == a["order"]
            assert solve_goal(view, goal, history).model_dump(mode="json") == a["plan"]
            history.append(a)
    view = inputs["P9"]["observation"]
    trace = json.loads((DOCS / f"{mode}-tools.json").read_bytes())
    assert trace[1]["result"] == inputs["P9"]["observation"]
    results = [e["result"] for e in trace if e["tool"] == "solve_group" and "result" in e]
    first, last = rows["P9"][mode]["attempts"]
    assert results == [joint_feedback(view, first, 2), joint_feedback(view, last, 0)]
    assert first["checks"]["routable"] and not first["checks"]["route_budget"]
    assert set(results[0]["failed_nets"]) == {"Net-(F1-Pad1)"}
    assert first["score"] == 0 and last["score"] == 100
    assert first["order"][-1] == "FB1" and last["order"][:2] == ["FB1", "C1"]
    if mode == "adaptive":
        assert rule_goal(view, results[0]).model_dump() == last["goal"]


@pytest.mark.parametrize("first", [["R1", "R1"], ["U1"], ["F1"], ["unknown"]])
def test_replay_rejects_invalid_priorities(tmp_path, first):
    data = json.loads((DOCS / "summary.json").read_bytes())
    row = next(r for r in data["cases"] if r["case"] == "P9" and r["mode"] == "hybrid")
    row["attempts"][0]["goal"]["first"] = first
    file = tmp_path / "summary.json"
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="distinct movable"):
        load_replay(file)


def test_rule_uses_feedback_and_no_reference(evidence):
    rows, inputs = evidence
    first = rows["P9"]["adaptive"]["attempts"][0]
    view = inputs["P9"]["observation"]
    msg = joint_feedback(view, first, 2)
    assert "reference" not in msg and "score" not in msg
    assert rule_goal(view, None).first == []
    assert rule_goal(view, msg).first == ["FB1", "C1"]
    altered = deepcopy(msg)
    altered["goal"]["first"] = ["FB1", "C1"]
    assert rule_goal(view, altered).scope == "refine"
    assert all(a["legal"] and not a["passed"] for a in rows["P9"]["search"]["attempts"])


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_joint_probe_and_replay(tmp_path):
    args = ["--out", str(tmp_path)]
    assert main(["place", "run", "--case", "P9", "--mode", "adaptive", *args]) == 0
    folder = next(tmp_path.iterdir())
    path = folder / "summary.json"
    data = json.loads(path.read_bytes())
    row = data["cases"][0]
    assert row["passed"] and len(row["attempts"]) == 2
    final = row["attempts"][-1]
    assert final["opens"] - final["probe"]["opens"] == 13
    assert final["probe"]["opens"] == data["inputs"]["P9"]["reference"]["probe"]["opens"]
    assert (folder / "P9/adaptive/02/probe.drc.json").exists()
    assert main(["place", "replay", str(path), *args]) == 0
