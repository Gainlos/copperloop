"""Paired scoring, boundary cases, measured trade-offs and beam exhaustion."""

import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.placement.dataset import TRADE, TradeGoal
from copperloop.placement.grade import grade
from copperloop.placement.runner import load_replay, result
from copperloop.placement.search import solve_goal
from copperloop.placement.trade import SCALES, WEIGHTS, comparisons, crowded, dominates, evaluate
from copperloop.real.sources import DEFAULT_CACHE, SOURCES

DOCS = Path(__file__).parents[1] / "docs" / "tradeoffs"


@pytest.fixture(scope="module")
def archive():
    return load_replay(DOCS / "summary.json")


@pytest.mark.parametrize(
    "name,value",
    [("compact", -1), ("separate", 5.1), ("spread", float("inf")), ("weights", {}), ("target", 0)],
)
def test_preferences_cannot_change_the_rubric(name, value):
    with pytest.raises(ValueError):
        TradeGoal.model_validate({"objective": "shortest", "scope": "global", name: value})


def test_scales_limits_and_hard_failure():
    for profile, w in WEIGHTS.items():
        assert sum(w.values()) == 100
        for factor in (-2, 0, 0.5, 1, 2):
            raw = {k: x + factor * (y - x) for k, (x, y) in SCALES.items()}
            t = evaluate(dict(raw=raw), profile, True)
            assert t["scores"][profile] == min(100, max(0, 100 * factor))
            assert grade({"trade": t}, None)["passed"] == (factor >= 0.75)
        failed = evaluate(dict(raw=raw), profile, False)
        assert failed["scores"] == {"compact": 0, "separate": 0} and not any(
            failed["points"].values()
        )


def test_crowding_counts_each_net_once_even_with_split_tracks():
    def track(x, u, y):
        return ["F.Cu", [x, y], [u, y], 0.2]

    a = dict(tracks=[track(0, 2, 0), track(2, 4, 0), track(1, 3, 0)])
    b = dict(tracks=[track(0, 4, 0.5)])
    assert crowded({"a": a, "b": b}) == pytest.approx(8)
    assert crowded({"a": a, "b": b, "c": b}) == pytest.approx(12)
    assert crowded({"a": a, "b": dict(tracks=[track(0, 4, 2)])}) == 0


@pytest.mark.parametrize("left,right", [("P10", "P11"), ("P12", "P13")])
def test_paired_conditions_and_real_rank_reversal(archive, left, right):
    rows, inputs = archive
    obs = [inputs[k]["observation"] for k in [left, right]]
    assert {k: v for k, v in obs[0].items() if k != "trade"} == {
        k: v for k, v in obs[1].items() if k != "trade"
    }
    for name in ("initial", "reference"):
        a, b = (inputs[k][name] for k in (left, right))
        # The task ID changes track UUIDs and KiCad's serialization order.
        probes = [deepcopy(item["probe"]) for item in (a, b)]
        for probe in probes:
            for net in probe["nets"].values():
                net["tracks"].sort()
        assert a["plan"] == b["plan"] and probes[0] == probes[1]
        assert a["trade"]["raw"] == b["trade"]["raw"]
        assert a["trade"]["feasible"] == (name == "reference")
    c, s = (rows[k]["adaptive"] for k in (left, right))
    compact = c["attempts"][c["selected"] - 1]["trade"]
    separate = s["attempts"][s["selected"] - 1]["trade"]
    assert compact["raw"]["area"] < separate["raw"]["area"]
    assert compact["raw"]["gap"] < separate["raw"]["gap"]
    assert compact["scores"]["compact"] > separate["scores"]["compact"]
    assert compact["scores"]["separate"] < separate["scores"]["separate"]


def test_frontier_and_best_retained(archive):
    rows, _ = archive
    data = json.loads((DOCS / "summary.json").read_bytes())
    pairs = comparisons(data["cases"])
    assert pairs == json.loads((DOCS / "tradeoffs.json").read_bytes())
    for pair in pairs.values():
        assert pair["policies"]["adaptive"]["reversal"]
        assert pair["policies"]["agent"]["reversal"] is None
        assert pair["policies"]["search"]["reversal"] is False
        feasible = [
            a["trade"]["raw"]
            for k in pair["cases"]
            for r in rows[k].values()
            for a in r["attempts"]
            if a["trade"]["feasible"]
        ]
        frontier = [m["raw"] for m in pair["frontier"]]
        assert all(not any(dominates(a, b) for a in feasible) for b in frontier)
        assert all(a in frontier or any(dominates(b, a) for b in frontier) for a in feasible)
    best = rows["P12"]["adaptive"]["attempts"][0]
    failed = rows["P12"]["pack"]["attempts"][0]
    row = result("P12", "search", [failed, best, failed])
    assert row["selected"] == 2 and row["score"] == best["score"] and not row["passed"]


def test_rebuild_and_recover_exhausted_refinement(archive):
    rows, inputs = archive
    for key in TRADE:
        for mode in ("adaptive", "hybrid"):
            history = []
            for a in rows[key][mode]["attempts"]:
                goal = TradeGoal.model_validate(a["goal"])
                plan = solve_goal(inputs[key]["observation"], goal, history)
                assert plan.model_dump(mode="json") == a["plan"]
                history.append(a)
    first = json.loads((DOCS / "initial-hybrid.json").read_bytes())
    goal = TradeGoal.model_validate(first["tools"][-1]["args"]["goal"])
    plan = solve_goal(inputs["P12"]["observation"], goal, first["row"]["attempts"])
    plan.check(TRADE["P12"])
    assert plan.model_dump(mode="json") != first["row"]["attempts"][0]["plan"]


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_real_tradeoff_replay(tmp_path):
    out = ["--out", str(tmp_path)]
    assert main(["place", "run", "--mode", "adaptive", "--case", "P12", *out]) == 0
    folder = next(tmp_path.iterdir())
    path = folder / "summary.json"
    row = json.loads(path.read_bytes())["cases"][0]
    assert row["passed"] and row["selected"] == 2
    assert (folder / "tradeoffs.json").is_file()
    assert main(["place", "replay", str(path), *out]) == 0
