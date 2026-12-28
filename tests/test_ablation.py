"""Validate counterfactual controls, task splits and the published v0.6.3 archive."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.placement import ablation as study
from copperloop.placement.controller import rule_goal
from copperloop.placement.dataset import Plan
from copperloop.placement.repair import FULL, Policy
from copperloop.placement.search import BEAM
from copperloop.planning.geometry import perimeter
from copperloop.real.sources import PLACEMENT_SOURCES

HERE = Path(__file__).resolve().parents[1] / "docs/ablation"


def read(name):
    return json.loads((HERE / name).read_bytes())


@pytest.fixture(scope="module")
def archive():
    import sys

    with pytest.MonkeyPatch.context() as mp:
        mp.syspath_prepend(str(HERE))
        import ablate
        import audit

        plan, jobs = ablate.inputs()
        yield audit, plan, jobs, read("summary.json")
        for name in ("ablate", "audit"):
            sys.modules.pop(name, None)


def test_rectangular_perimeter_reversed_and_degenerate():
    shape = '(gr_rect (start 8 6) (end 3 1) (layer "Edge.Cuts"))'
    assert perimeter(loads(f"(board {shape})")).area == 25
    for text in [shape.replace("3 1", "8 1"), shape + shape, shape.replace("gr_rect", "gr_circle")]:
        with pytest.raises(ValueError):
            perimeter(loads(f"(board {text})"))


def test_new_boards_have_verified_witnesses_and_disjoint_sources(archive):
    _, plan, jobs, _ = archive
    calibration = read("admission.json")
    assert set(calibration["protocol"]["boards"]) == {"thermo", "flight"}
    assert calibration["protocol"]["sources"] == {
        k: PLACEMENT_SOURCES[k] for k in ("thermo", "flight")
    }
    assert len({p["repo"] for p in PLACEMENT_SOURCES.values()}) == 4
    new = {k for k, s in plan["cases"].items() if s["split"] == "new"}
    models = read("models.json")["trials"]
    assert (
        new == set(models) == {r["id"] for r in calibration["cases"] if r["status"] == "accepted"}
    )
    assert len(new) == 12 and len(jobs) == 31
    for item in calibration["cases"]:
        assert item["witness"]["passed"] and not item["initial"]["passed"]
        assert item["witness"]["score"] >= 75
    assert sum(r["passed"] for r in models.values()) == 11


def test_study_recomputes_all_pairs_and_render(archive, tmp_path):
    audit, plan, jobs, data = archive
    assert plan == read("protocol.json")
    audit.report(tmp_path, data, plan, jobs)
    stats = json.loads((tmp_path / "statistics.json").read_bytes())
    assert stats == read("statistics.json")
    assert stats["counts"] == dict(states=88, measurements=257, retries=552)
    assert stats["groups"]["old/model"]["single"]["passed"] == 11
    assert stats["groups"]["new/start"]["original"]["gains"] == 1
    assert stats["groups"]["new/start"]["original"]["losses"] == 1
    assert stats["groups"]["new/start"]["latest"]["changed"] == 1
    html = (tmp_path / "index.html").read_text()
    payload = json.loads(html.split('id="data" type="application/json">')[1].split("</script>")[0])
    assert payload["cases"] == data["cases"]


def test_policies_are_single_changes_and_missing_prior_goal_is_supported():
    assert (
        dict(
            full=FULL,
            latest=Policy(backtrack=False),
            no_access=Policy(access=False),
            single=Policy(restart=False),
            original=None,
        )
        == study.POLICIES
    )
    r = rule_goal(dict(links=[], moving={}), dict(failed_pairs=[], failed_nets={}, goal=None))
    assert r.scope == "global"


def test_latest_only_changes_the_anchor_when_backtracking(archive):
    _, _, _, data = archive
    for case in data["cases"].values():
        for state in case["states"]:
            arms = state["arms"]
            a = arms["full"]["attempts"]
            b = arms["latest"]["attempts"]
            assert a[0] == b[0]
            if not any(s["repair"]["backtrack"] for s in a):
                assert a == b
            for step in arms["single"]["attempts"]:
                assert step["repair"]["widths"] == [BEAM]
                assert step["repair"]["chosen"] != "restart"
            for step in arms["no_access"]["attempts"]:
                assert all(
                    c["access"] == 0 for b in step["repair"]["branches"] for c in b["options"]
                )


@pytest.mark.parametrize(
    "bad",
    [
        "start",
        "score",
        "request",
        "missing",
        "selected",
        "repeated",
        "budget",
        "anchor",
        "proxy",
        "arm",
    ],
)
def test_report_rejects_tampering(archive, bad):
    audit, _, jobs, data = archive
    key = "THERMO-01S"
    case = deepcopy(data["cases"][key])
    s = case["states"][0]
    r = s["arms"]["full"]
    a = r["attempts"][-1]
    if bad == "start":
        s["start"] = 1
    elif bad == "score":
        case["measurements"][r["selected"]]["score"] += 0.5
    elif bad == "request":
        s["requests"][0]["first"] = []
    elif bad == "missing":
        case["states"].pop()
    elif bad == "selected":
        r["selected"] = s["start"]
    elif bad == "repeated":
        a["index"] = s["start"]
    elif bad == "budget":
        a["repair"]["widths"] = [48]
    elif bad == "anchor":
        a["repair"]["anchor"] = 2
    elif bad == "proxy":
        a["repair"]["branches"][0]["options"][0]["merit"] += 1
    else:
        del s["arms"]["single"]
    with pytest.raises(ValueError):
        audit.check_case(case, *jobs[key])


def test_solver_exhaustion_and_infrastructure_errors(monkeypatch):
    row = dict(passed=False, score=40, trade=dict(feasible=True), legal=True)

    def fail(*args):
        raise ValueError("No distinct placement for recovery")

    monkeypatch.setattr(study, "propose", fail)
    assert study.run_arm({}, 0, [None], FULL, None, [row])["stop"] == "exhausted"

    def fault(*args):
        raise ValueError("KiCad failed")

    monkeypatch.setattr(study, "propose", fault)
    with pytest.raises(ValueError, match="KiCad failed"):
        study.run_arm({}, 0, [None], FULL, None, [row])


def test_cache_never_shares_policy_history(archive, monkeypatch):
    _, _, jobs, data = archive
    task, seeds = jobs["THERMO-01S"]
    records = data["cases"]["THERMO-01S"]["measurements"]
    # Every solver independently selects the same two new poses.
    measured = []
    starts = []

    def submit(i, plan):
        measured.append(i)
        r = records[i]
        return dict(**r, trade=dict(feasible=all(r["checks"].values()), raw=r["raw"]), legal=True)

    def choose(view, goal, history, policy):
        starts.append([r["score"] for r in history])
        return Plan.model_validate(records[len(history)]["plan"]), None

    monkeypatch.setattr(
        study, "requests", lambda v, r: [study.TradeGoal(scope="global", objective="shortest")] * 2
    )
    monkeypatch.setattr(study, "propose", choose)
    monkeypatch.setattr(study, "failures", lambda v, r: r["faults"])
    study.compare(task["observation"], seeds[:1], submit)
    assert measured == [0, 1, 2]
    assert starts == [[0], [0, 0]] * 5


def test_factorial_matches_all_four_overlapping_policies(archive):
    import interaction

    _, _, _, data = archive
    study_data = read("interaction.json")
    case = data["cases"][interaction.KEY]
    interaction.check(study_data, case)
    assert sum(row["passed"] for row in study_data["combinations"]) == 7
    study_data["combinations"].pop()
    with pytest.raises(ValueError, match="factorial"):
        interaction.check(study_data, case)
