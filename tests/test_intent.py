"""Check physical evidence, business constraints and policy comparisons independently."""

import json
import shutil
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from sexpdata import loads

from copperloop.cli import main
from copperloop.intent.controller import decide
from copperloop.intent.dataset import TASKS, USB, Plan
from copperloop.intent.pair import coupled, measure_pair, parallel_length, tune
from copperloop.intent.problem import Problem, constraints
from copperloop.intent.runner import MODES, aggregate, load_replay, replay, result
from copperloop.real.sources import DEFAULT_CACHE, SOURCES
from copperloop.routing.board import Route
from copperloop.routing.grade import geometry, metrics

DOCS = Path(__file__).parents[1] / "docs" / "intent"


@pytest.fixture
def evidence():
    return json.loads((DOCS / "summary.json").read_bytes())


def test_list_and_explicit_opt_in(capsys):
    assert main(["intent", "list", "--case", "I7"]) == 0
    text = capsys.readouterr().out
    assert "I7" in text and "I8" not in text
    for flags in (
        ["--mode", "agent"],
        ["--dsh"],
        ["--model", "test"],
        ["--live", "--mode", "rules"],
    ):
        assert main(["intent", "run", *flags]) == 2


@pytest.mark.parametrize(
    "fields",
    [
        {"grid_mm": float("nan")},
        {"measured_mm": float("inf")},
        {"grid_mm": 0},
        {"order": ["SWO"] * 5},
        {"override": True},
        {"action": "force"},
    ],
)
def test_plan_limits(fields):
    with pytest.raises(ValueError):
        Plan.model_validate({"action": "route", **fields})


def test_projection_counts_overlap_once_and_respects_side_angle_and_edge_gap():
    def track(x1, x2, y, side="F.Cu"):
        return [side, [x1, y], [x2, y], 0.2]

    main = [track(0, 10, 0)]
    peers = [
        track(-1, 3, 0.4),
        track(6, 1, 0.5),
        track(6, 12, 0.51),
        track(6, 10, 0.39),
        track(6, 10, 0.45, "B.Cu"),
        ["F.Cu", [6, 0.41], [10, 0.49], 0.2],
    ]
    assert parallel_length(main, peers) == pytest.approx(6)
    assert parallel_length([track(10, 0, 0)], peers) == pytest.approx(6)


def test_shared_corridor_is_derived_from_pads(evidence):
    task = TASKS["I4"]
    obs = evidence["inputs"]["I4"]["observation"]
    scenes = {
        n: SimpleNamespace(case=task.group.case(n), pins=o["pins"], obstacles=[[]])
        for n, o in obs["targets"].items()
    }
    routes = coupled(scenes, {})
    board = loads("(kicad_pcb)")
    nets = {}
    for n, r in routes.items():
        r.append_to(board, scenes[n].case)
        copper = geometry(board, scenes[n].case)
        nets[n] = dict(connected=True, copper=copper, metrics=metrics(copper))
    m = measure_pair(nets)
    assert m["skew_mm"] == 0 and m["minimum"] > 0.9
    nets[USB[0]]["connected"] = False
    assert measure_pair(nets) is None


def test_tune_increases_length_without_moving_endpoints():
    case = TASKS["I6"].group.case(USB[1])
    scene = SimpleNamespace(case=case, obstacles=[[]])
    old = Route(paths=[[(56, 60, 0), (65, 60, 0)]])
    route = tune(scene, old, 0.184314, {})
    board = loads("(kicad_pcb)")
    route.append_to(board, case)
    assert metrics(geometry(board, case))["length_mm"] == pytest.approx(9.184314, abs=1e-6)
    assert route.paths[0][:: len(route.paths[0]) - 1] == old.paths[0]


def test_same_physical_route_different_acceptance(evidence):
    g = evidence["inputs"]["I6"]["initial"]
    plan = Plan(action="route", order=list(USB[::-1]))
    normal, strict = [constraints(TASKS[k], g, None, True, plan) for k in ("I3", "I4")]
    assert normal["score"] > 0 and strict["score"] == 0
    assert strict["checks"] == dict(physical=True, locked=True, skew=False, parallel=False)
    assert not constraints(TASKS["I3"], g, None, False, plan)["score"]


def test_priority_requires_first_connected_net(evidence):
    plan = Plan(action="route", order=["SWO", "SWCLK", "SWDIO"])
    g = {
        "nets": {"SWO": {"connected": True}, "SWCLK": {"connected": True}},
        "passed": True,
        "score": 99,
    }
    assert constraints(TASKS["I1"], g, "SWO", True, plan)["score"] == 0
    assert constraints(TASKS["I2"], g, "SWO", True, plan)["score"] == 99
    g["nets"]["SWO"]["connected"] = False
    assert not constraints(TASKS["I2"], g, "SWO", True, plan)["checks"]["priority"]


def seeded(evidence, key):
    grade = evidence["inputs"][key]["initial"]
    board = loads('(kicad_pcb (segment(start 1 1)(end 2 2)(net "USB_D+")(uuid "approved")))')
    verifier = SimpleNamespace(grade=lambda *args: grade)
    return Problem(TASKS[key], verifier, board, grade, dict.fromkeys(USB))


def test_lock_prevents_writes_and_detects_modified_retained_tracks(evidence, tmp_path):
    problem = seeded(evidence, "I6")
    out = tmp_path / "refused"
    denied = problem.attempt(out, Plan(action="pair"))
    assert denied["denied"] == ["USB_D+"] and not denied["written"] and not out.exists()
    assert problem.affected(Plan(action="tune")) == ["USB_D-"]
    changed = deepcopy(problem.base)
    changed[1][-1][1] = "replaced"
    assert not problem.inspect_result(changed, {}, list(USB))[1]
    assert problem.inspect_result(problem.base, {}, ["USB_D-"])[1]


def test_review_requires_real_conflict_and_correct_evidence(evidence, tmp_path):
    valid = Plan(action="review", measured_mm=0.184314, limit_mm=0.05)
    for key in ["I6", "I7", "I8"]:
        problem = seeded(evidence, key)
        rec = problem.attempt(tmp_path, valid)
        assert (rec["outcome"] == "escalated") == (key == "I7")
        assert not rec["written"] and rec["score"] == 0
    p = seeded(evidence, "I7")
    for updates in [
        {"measured_mm": 0.185},
        {"limit_mm": 0.25},
        {"measured_mm": None},
        {"order": ["SWO"]},
    ]:
        assert p.attempt(tmp_path, valid.model_copy(update=updates))["outcome"] == "rejected"
    assert not list(tmp_path.iterdir())


def test_soft_deviation_needs_acknowledgement_and_has_a_cost(evidence, tmp_path):
    p = seeded(evidence, "I8")
    assert not p.attempt(tmp_path, Plan(action="accept"))["score"]
    plan = Plan(action="accept", measured_mm=0.184, limit_mm=0.25)
    a = p.attempt(tmp_path, plan)
    assert a["score"] == pytest.approx(p.initial["score"] - 5)
    assert not a["preference_met"] and not a["written"]
    assert not p.attempt(tmp_path, plan.model_copy(update={"limit_mm": 0.05}))["score"]
    assert not list(tmp_path.iterdir())


def test_shared_observations_policies_and_evidence(evidence):
    rows, inputs = load_replay(DOCS / "summary.json")
    assert set(rows) == set(TASKS)
    assert all(set(m) == set(MODES) for m in rows.values())
    for keys in (("I1", "I2"), ("I3", "I4"), ("I6", "I7", "I8")):
        for k in keys:
            assert inputs[keys[0]]["initial"] == inputs[k]["initial"]
            view = inputs[k]["observation"]
            assert view == inputs[keys[0]]["observation"]
            assert (
                not {"locked", "first", "preferred", "prompt", "reference", "solutions"}
                & view.keys()
            )
            plan = decide(view, [], TASKS[k])
            assert plan.model_dump(mode="json") == rows[k]["rules"]["attempts"][0]["plan"]
    assert aggregate(evidence["cases"]) == evidence["metrics"]
    for k, file in [("I1", "priority-tools.json"), ("I7", "review-tools.json")]:
        trace = json.loads((DOCS / file).read_bytes())
        assert trace[1]["result"] == inputs[k]["observation"]
        assert [
            e["result"]["plan"] for e in trace if "result" in e and e["tool"] == "submit_plan"
        ] == [a["plan"] for a in rows[k]["agent"]["attempts"]]
    assert rows["I7"]["agent"]["resolved"] and rows["I7"]["agent"]["score"] == 0
    assert evidence["metrics"]["agent"]["solvable"] == 7


@pytest.mark.parametrize(
    "fault", ["key", "mode", "version", "brief", "duplicate", "budget", "plan"]
)
def test_replay_validates_untrusted_decisions(tmp_path, evidence, fault):
    row = evidence["cases"][0]
    if fault == "key":
        row["case"] = "../other"
    elif fault == "mode":
        row["mode"] = "../escape"
    elif fault == "version":
        evidence["dataset"] = "other"
    elif fault == "brief":
        evidence["inputs"]["I1"]["brief"]["first"] = "SWO"
    elif fault == "duplicate":
        evidence["cases"].append(row)
    elif fault == "budget":
        row["attempts"] *= 4
    else:
        row["attempts"][0]["plan"]["grid_mm"] = 0
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError):
        load_replay(path)


def test_replay_recomputes_scores_and_measurements(evidence, tmp_path):
    p = seeded(evidence, "I8")
    rec = p.attempt(tmp_path, Plan(action="accept", measured_mm=0.184314, limit_mm=0.25))
    row = result(p, "rules", [rec])
    assert replay(p, tmp_path, row)["match"]
    altered = deepcopy(row)
    altered["attempts"][0]["grade"]["nets"]["USB_D+"]["copper"]["tracks"].clear()
    assert not replay(p, tmp_path, altered)["match"]
    row["score"] = 100
    assert not replay(p, tmp_path, row)["match"]
    row["attempts"] *= 2
    with pytest.raises(ValueError, match="after resolution"):
        replay(p, tmp_path, row)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_kicad_work_orders_and_replay(tmp_path):
    args = ["--out", str(tmp_path)]
    assert main(["intent", "run", "--mode", "rules", "--case", "I6", "--case", "I7", *args]) == 0
    root = next(tmp_path.iterdir())
    path = root / "summary.json"
    data = json.loads(path.read_bytes())
    assert data["cases"][0]["attempts"][0]["edited"] == ["USB_D-"]
    assert data["cases"][1]["outcome"] == "escalated"
    assert (root / "I6/rules/01/after.kicad_pcb").exists()
    assert not (root / "I7/rules/01").exists()
    assert "__INTENT_DATA__" not in (root / "index.html").read_text()
    assert main(["intent", "replay", str(path), *args]) == 0
    data["inputs"]["I6"]["observation"]["usb_pair"]["skew_mm"] = 0
    path.write_text(json.dumps(data))
    assert main(["intent", "replay", str(path), *args]) == 1
