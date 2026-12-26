"""Budget-sensitive retrieval, branch retirement, balanced controls and offline replay."""

import asyncio
import json
import shutil
from collections import Counter
from copy import deepcopy
from itertools import permutations
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.placement.adaptive import MODE, MODES, AdaptivePool, offer
from copperloop.placement.board import prepare_board
from copperloop.placement.dataset import TRADE
from copperloop.placement.memory import Decision, build_memory
from copperloop.placement.runner import Problem, result
from copperloop.placement.study import ADAPTIVE_REPEATS, compact, protocol, schedule
from copperloop.placement.study_stats import analyze
from copperloop.placement.study_verify import check_row, validate
from copperloop.placement.transfer import import_plans, replay_policy
from copperloop.placement.transfer_agent import execute
from copperloop.real.sources import DEFAULT_CACHE, SOURCES

DOCS = Path(__file__).parents[1] / "docs" / "adaptive"
HISTORY = DOCS.parent / "tradeoffs" / "summary.json"
GLOBAL = Decision(method="global", goal={"scope": "global", "objective": "balanced", "compact": 2})
LOCAL = Decision(
    method="refine",
    candidate_id="H05",
    goal={"scope": "refine", "objective": "shortest", "compact": 3, "separate": 2, "spread": 1},
)


@pytest.fixture(scope="module")
def data():
    return json.loads((DOCS / "summary.json").read_bytes())


def pool(data, key):
    return AdaptivePool(TRADE[key], data["inputs"][key]["history"]["audit"])


@pytest.mark.parametrize("n", ADAPTIVE_REPEATS)
def test_balanced_predecessors_and_positions(n):
    for k in TRADE:
        rows = list(schedule(k, n, True))
        counts = Counter((position, m) for _, position, m in rows)
        assert len(counts) == 16 and set(counts.values()) == {n // 4}
        orders = [[m for j, _, m in rows if j == i] for i in range(1, n + 1)]
        assert all(set(o) == set(MODES) for o in orders)
        assert Counter(pair for o in orders for pair in zip(o, o[1:], strict=False)) == {
            pair: n // 4 for pair in permutations(MODES, 2)
        }


def test_policy_preview_is_free(tmp_path, capsys):
    prefix = ["place", "study", "--adaptive", "--history", str(HISTORY), "--out", str(tmp_path)]
    assert main(prefix) == 0
    assert "64 model trials" in capsys.readouterr().out
    assert main([*prefix, "--repeats", "6"]) == 2
    assert main([*prefix, "--dsh"]) == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("score", "source", "left", "best", "expected"),
    [
        (75, 95, 1, 74, "ready"),
        (69, 69, 3, 0, "near"),
        (69, 70, 3, 0, "too_far"),
        (72, 72, 2, 0, "near"),
        (72, 72, 1, 0, "too_far"),
        (72, 73, 2, 0, "too_far"),
        (74, 60, 3, 74, "outperformed"),
        (74, 60, 3, 74.1, "outperformed"),
    ],
)
def test_offer_boundary(score, source, left, best, expected):
    assert offer([dict(target_score=score, source_score=source)], left, best)["status"] == expected
    assert offer([], left, best)["status"] == "empty"


def test_pool_does_not_leak_history(data):
    for key in TRADE:
        p = pool(data, key)
        assert not p.plans and not p.feedback()["candidates"]
        assert "H0" not in json.dumps(p.feedback())
        assert p.can_retrieve() == (key in ("P10", "P13"))
        if not p.can_retrieve():
            with pytest.raises(ValueError):
                p.retrieve()
        with pytest.raises(ValueError):
            p.check(LOCAL)


def test_late_query_and_expiry(data):
    p = pool(data, "P10")
    p.retrieve()
    with pytest.raises(ValueError):
        p.retrieve()
    with pytest.raises(ValueError):
        p.check(Decision(method="reuse", candidate_id="H05"))
    p.check(LOCAL)
    p.observe(GLOBAL, 55, None)
    assert p.state()["status"] == "expired" and p.feedback()["candidates"] == []
    with pytest.raises(ValueError):
        p.check(LOCAL)
    p = pool(data, "P13")
    p.observe(GLOBAL, 69, None)
    p.observe(GLOBAL, 71, None)
    assert p.retrieve()["id"] == "H11"
    assert p.evidence()["retrieved"]["after"] == 2
    p.check(Decision(method="reuse", candidate_id="H11"))


def test_failed_branch_stays_retired(data):
    p = pool(data, "P10")
    p.retrieve()
    p.observe(LOCAL, 73, "T01")
    assert p.feedback()["memory"]["status"] == "restart"
    assert p.blocked == {"H05", "T01"}
    with pytest.raises(ValueError, match="global"):
        p.check(LOCAL)
    p.check(GLOBAL)
    p.observe(GLOBAL, 60, "T02")
    assert p.best == 73
    for cid in ["T01", "H05"]:
        with pytest.raises(ValueError):
            p.check(LOCAL.model_copy(update={"candidate_id": cid}))
    assert not p.can_retrieve()


def test_archive_and_statistics(data):
    plan = json.loads((DOCS / "protocol.json").read_bytes())
    version, seeds = import_plans(HISTORY, TRADE)
    assert data["protocol"] == plan == protocol(TRADE, 4, version, "deepseek:deepseek-flash", True)
    assert validate(data)[0] == seeds
    stats = analyze(data)
    assert stats == json.loads((DOCS / "statistics.json").read_bytes())
    modes = stats["groups"]["all"]["modes"]
    assert set(modes) == set(MODES)
    for group in stats["groups"].values():
        r = group["retrieval"]
        assert (
            r["passed_after_restart"]
            <= r["restarts"]
            <= r["misses"]
            <= r["transfers"]
            <= r["retrieved"]
        )
        assert r["transfers"] == group["modes"][MODE]["history_used"]
        assert len(group["pairs"]) == 6
        for comparison in group["pairs"].values():
            assert (
                sum(comparison[k] for k in ("losses", "gains", "both_pass", "both_fail"))
                == comparison["n"]
            )


@pytest.mark.parametrize(
    "tamper", ["config", "missing", "late", "wrong_id", "events", "blocked", "timestamp", "mode"]
)
def test_tampered_archive_rejected(data, tamper):
    altered = deepcopy(data)
    row = next(r for r in altered["trials"] if r.get("memory", {}).get("retrieved"))
    m = row["memory"]
    if tamper == "config":
        altered["protocol"]["drop_penalty"] = 0
    if tamper == "missing":
        m["retrieved"] = None
    if tamper == "late":
        m["retrieved"]["after"] = 3
    if tamper == "wrong_id":
        m["retrieved"]["id"] = "H99"
    if tamper == "events":
        m["events"][0]["restarted"] = True
    if tamper == "blocked":
        m["blocked"] = ["H99"]
    if tamper == "timestamp":
        m["retrieved"]["after"] = -1
    if tamper == "mode":
        row["mode"] = "agent_memory"
    with pytest.raises(ValueError):
        validate(altered)


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_scripted_restart_mcp_and_kicad(tmp_path):
    """Replay two independently chosen v0.5.8 goals as an explicit recovery drill."""
    source, opens = prepare_board(tmp_path, DEFAULT_CACHE)
    task = TRADE["P10"]
    problem = Problem(tmp_path, task, source, opens)
    _, seeds = import_plans(HISTORY, ["P10"])
    audit = build_memory(problem, tmp_path / "history", seeds["P10"])
    p = AdaptivePool(task, audit)
    steps = iter(
        [
            ToolCallPart("inspect_placement", {}),
            ToolCallPart("retrieve_candidate", {}),
            ToolCallPart("choose_placement", dict(decision=LOCAL.model_dump(mode="json"))),
            ToolCallPart("restart_search", dict(goal=GLOBAL.goal.model_dump(mode="json"))),
            TextPart("Done."),
        ]
    )
    visible = []

    def decide(messages, info):
        visible.append({t.name for t in info.function_tools})
        return ModelResponse(parts=[next(steps)])

    attempts, error, usage = asyncio.run(execute(tmp_path, problem, p, FunctionModel(decide)))
    assert not error
    assert visible[1] == {"retrieve_candidate", "choose_placement"}
    assert visible[2] == {"choose_placement"} and visible[3] == {"restart_search"}
    assert [a["score"] for a in attempts] == [73.816, 76.526]
    assert p.blocked == {"H05", "T01"} and p.events[1]["restarted"]
    row = compact(result(task.id, MODE, attempts, error, usage), 1, 3, p)
    check_row(row, task, audit)
    fresh = AdaptivePool(task, audit)
    replayed, _, _ = replay_policy(problem, tmp_path / "replay", fresh, row)
    assert fresh.evidence() == p.evidence()
    assert [r["score"] for r in replayed] == [73.816, 76.526]
