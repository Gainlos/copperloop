"""Causal isolation, candidate provenance, host measurements and decision replay."""

import json
import shutil
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from copperloop.cli import arguments, main
from copperloop.placement import memory
from copperloop.placement.controller import MODES
from copperloop.placement.dataset import TRADE, Plan
from copperloop.placement.memory import (
    COLD,
    PAIRS,
    POLICIES,
    SCREENED,
    Decision,
    Portfolio,
    identity,
    paired_outcomes,
    source_task,
    validate_seeds,
)
from copperloop.placement.runner import aggregate
from copperloop.placement.transfer import import_plans, replay_policy, validate_archive
from copperloop.policies import select_policies
from copperloop.real.sources import DEFAULT_CACHE, SOURCES

DOCS = Path(__file__).parents[1] / "docs" / "transfer"
HISTORY = DOCS.parent / "tradeoffs" / "summary.json"


@pytest.fixture(scope="module")
def archive():
    return json.loads((DOCS / "summary.json").read_bytes())


def test_live_gate(monkeypatch):
    prefix = ["place", "transfer", "--history", str(HISTORY)]
    assert select_policies(arguments(prefix), POLICIES, memory.LIVE) == (POLICIES[:2], None)
    for flags in (
        ["--mode", "agent_memory"],
        ["--dsh"],
        ["--model", "x"],
        ["--live", "--mode", "rule_cold"],
    ):
        assert main([*prefix, *flags]) == 2
    monkeypatch.setattr("copperloop.policies.live_model", lambda name, dsh: "live")
    assert select_policies(arguments([*prefix, "--live"]), POLICIES, memory.LIVE) == (
        POLICIES,
        "live",
    )


@pytest.mark.parametrize(
    "choice",
    [
        {"method": "reuse"},
        {"method": "reuse", "candidate_id": "../reference"},
        {
            "method": "reuse",
            "candidate_id": "H01",
            "goal": {"scope": "global", "objective": "shortest"},
        },
        {
            "method": "global",
            "candidate_id": "H01",
            "goal": {"scope": "global", "objective": "shortest"},
        },
        {
            "method": "refine",
            "candidate_id": "T01",
            "goal": {"scope": "global", "objective": "shortest"},
        },
        {"method": "refine", "goal": {"scope": "refine", "objective": "shortest"}},
        {"method": "reuse", "candidate_id": "T02", "score": 100},
    ],
)
def test_typed_decisions(choice):
    with pytest.raises(ValidationError):
        Decision.model_validate(choice)


def test_archives_have_only_opposite_independent_history(archive):
    _, seeds = import_plans(HISTORY, TRADE)
    for key, peer in PAIRS.items():
        assert {s.case for s in seeds[key]} == {peer}
        assert [s.model_dump(mode="json") for s in seeds[key]] == [
            a["seed"] for a in archive["inputs"][key]["history"]["audit"]
        ]
    _, next_generation = import_plans(DOCS / "summary.json", TRADE)
    for key, items in next_generation.items():
        assert {s.mode for s in items} == set(COLD)
        assert all(s.case == PAIRS[key] for s in items)
    with pytest.raises(ValueError, match="identical hard constraints"):
        source_task(replace(TRADE["P12"], window=(1, 2, 3, 4)))


@pytest.mark.parametrize(
    "change",
    [{"case": "P13"}, {"case": "P10"}, {"mode": "agent_memory"}, {"attempt": 3}, {"score": 88}],
)
def test_ineligible_seeds(archive, change):
    item = archive["inputs"]["P13"]["history"]["audit"][0]["seed"]
    with pytest.raises(ValueError):
        validate_seeds(TRADE["P13"], [item | change], MODES)


def test_dedup_and_remeasurement(monkeypatch, tmp_path, archive):
    task = TRADE["P13"]
    sample = archive["inputs"][task.id]["history"]["audit"][-1]
    first = sample["seed"] | dict(attempt=1)
    second = deepcopy(first)
    second["attempt"] = 2
    second["plan"]["placements"].reverse()
    seeds = validate_seeds(task, [first, second], MODES)
    assert identity(seeds[0].plan) == identity(seeds[1].plan)
    monkeypatch.setattr(memory, "move", lambda board, task, plan: board)
    calls = []

    def check(board, source, plan, folder, opens, project):
        calls.append(source.id)
        return dict(checks={"route_budget": False}, trade={"raw": sample["metrics"]})

    monkeypatch.setattr(memory, "measure", check)
    problem = SimpleNamespace(task=task, base=object(), opens=113, project=None)
    audit = memory.build_memory(problem, tmp_path, seeds)
    assert calls == ["P12"] and audit[1]["duplicate_of"] == "H01"
    assert not Portfolio(task, audit).ranked()


def test_real_ranking_and_scope(archive):
    history = archive["inputs"]["P13"]["history"]
    task = TRADE["P13"]
    audit = history["audit"]
    cold = Portfolio.for_policy(task, audit, "agent_cold")
    warm = Portfolio.for_policy(task, audit, "agent_memory")
    hit = warm.ranked()[0]
    assert hit["id"] == "H11" and hit["source_score"] == 79.365 and hit["target_score"] == 77.17
    assert warm.ranked() == history["ranked"]
    assert len(warm.ranked()) == 6 and not cold.ranked()
    assert [
        len(
            Portfolio.for_policy(
                TRADE[k], archive["inputs"][k]["history"]["audit"], SCREENED
            ).ranked()
        )
        for k in TRADE
    ] == [1, 0, 0, 1]
    with pytest.raises(ValueError, match="Unknown or infeasible"):
        cold.submit(None, None, Decision(method="reuse", candidate_id="H11"), [])
    with pytest.raises(ValueError, match="Unknown or infeasible"):
        warm.submit(None, None, Decision(method="reuse", candidate_id="H01"), [])


def test_named_reuse_requires_remeasurement_and_cannot_repeat(archive, tmp_path):
    audit = archive["inputs"]["P13"]["history"]["audit"]
    pool = Portfolio(TRADE["P13"], audit)
    choice = Decision(method="reuse", candidate_id="H11")
    seen = []

    def submit(folder, plan):
        seen.append(plan)
        return dict(trade={"feasible": False}, passed=False, score=0)

    problem = SimpleNamespace(submit=submit)
    row = pool.submit(problem, tmp_path, choice, [])
    assert seen == [Plan.model_validate(audit[-1]["seed"]["plan"])] and row["score"] == 0
    with pytest.raises(ValueError, match="already submitted"):
        pool.submit(problem, tmp_path, choice, [row])


def test_foreign_or_tampered_history_is_rejected(archive):
    for field, value in [("source", "different"), ("dataset", "unsupported")]:
        with pytest.raises(ValueError):
            validate_archive(archive | {field: value})
    fake = deepcopy(archive)
    row = next(r for r in fake["cases"] if r["mode"] == "agent_cold")
    row["attempts"][0]["decision"] = dict(method="reuse", candidate_id="H11")
    with pytest.raises(ValueError, match="Cold policy"):
        validate_archive(fake)


def test_decisions_replay_in_isolation(archive, tmp_path):
    prior, _ = validate_archive(archive)
    for key, rows in prior.items():
        item = archive["inputs"][key]
        assert set(rows) == set(POLICIES)
        for mode, row in rows.items():
            pool = Portfolio.for_policy(TRADE[key], item["history"]["audit"], mode)

            def submit(folder, plan, row=row):
                expected = row["attempts"][int(folder.name) - 1]
                assert plan.model_dump(mode="json") == expected["plan"]
                return {
                    k: v
                    for k, v in expected.items()
                    if k not in ("decision", "goal", "order", "candidate_id")
                }

            problem = SimpleNamespace(submit=submit, view=item["observation"])
            records, _, _ = replay_policy(problem, tmp_path, pool, row)
            assert row["attempts"] == records and row["candidates"] == pool.ranked()
    assert paired_outcomes(archive) == json.loads((DOCS / "transfer.json").read_bytes())


@pytest.mark.skipif(
    not shutil.which("kicad-cli")
    or not (DEFAULT_CACHE / "stm32" / SOURCES["stm32"]["commit"]).is_dir(),
    reason="Requires KiCad and bench fetch",
)
def test_real_history_transfer_and_standalone_replay(tmp_path):
    source = json.loads(HISTORY.read_bytes())
    source["cases"] = [r for r in source["cases"] if r["case"] == "P12" and r["mode"] == "hybrid"]
    source["inputs"] = {"P12": source["inputs"]["P12"]}
    source["metrics"] = aggregate(source["cases"])
    # Neither forged values nor input controls are sources of credit.
    source["cases"][0]["attempts"][-1]["trade"]["scores"]["separate"] = 100
    path = tmp_path / "history.json"
    path.write_text(json.dumps(source))
    out = tmp_path / "out"
    assert (
        main(
            [
                "place",
                "transfer",
                "--history",
                str(path),
                "--mode",
                "rule_memory",
                "--case",
                "P13",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    summary = next(out.glob("*/summary.json"))
    data = json.loads(summary.read_bytes())
    attempt = data["cases"][0]["attempts"][0]
    assert attempt["decision"]["method"] == "reuse" and attempt["score"] == 77.17
    assert (summary.parent / "P13/rule_memory/01/probe.kicad_pcb").exists()
    path.unlink()
    assert main(["place", "replay", str(summary), "--out", str(out)]) == 0
    attempt["score"] = 99
    summary.write_text(json.dumps(data))
    assert main(["place", "replay", str(summary), "--out", str(out)]) == 1
