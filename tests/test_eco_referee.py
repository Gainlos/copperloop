import asyncio
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from copperloop.eco.paired import referee as f

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def load(path):
    return json.loads((DOC / path).read_bytes())


@pytest.fixture(scope="module")
def inputs():
    panel = load("translate/summary.json")
    assert f.digest(panel) == f.PANEL_HASH
    stats = load("translate/statistics.json")
    cards, refs = f.cases(panel, stats)
    return panel, cards, refs, stats


def test_swap_only_changes_option_order(inputs):
    panel, cards, refs, stats = inputs
    assert len(cards) == 9 and len(refs) == 76
    assert sum(bool(r["card"]) for r in refs) == 40
    for facts in cards.values():
        a, b = [json.loads(f.prompt(facts, i)) for i in (0, 1)]
        assert a.pop("X") == b.pop("Y") and a.pop("Y") == b.pop("X") and a == b
        assert set(a) == {
            "bodies",
            "slots",
            "remaining",
            "failures",
            "grid_mm",
            "cap_mm",
            "skew_limit_mm",
        }
        for failure in a["failures"]:
            assert set(failure) == {"a", "b", "fixed", "copper", "order"}
    first = next(g for g in stats["groups"] if g["diverged_at"])
    rows = deepcopy(panel["cases"][first["case"]])
    i = first["index"] * 2
    for r in rows["rows"][i - 2 : i]:
        r["replies"] = r["replies"][: first["diverged_at"] - 1]
        r["attempts"] = r["attempts"][: first["diverged_at"]]
        r["attempts"][-1] = {"proposal": r["attempts"][-1]["proposal"]}
    blind, subset = f.cases({"cases": {first["case"]: rows}}, {"groups": [first]})
    assert blind == {subset[0]["card"]: cards[subset[0]["card"]]}


def test_counterfactual_includes_every_start_and_binds_answers(inputs):
    data = load("referee/summary.json")
    s = f.audit(data, *inputs)
    assert s == load("referee/statistics.json")
    assert [s["totals"][m]["passed"] for m in f.METHODS] == [57, 61, 76, 62, 73, 76]
    assert len(s["flipped"]) == 4
    for r in s["rows"]:
        if r["card"] in s["flipped"]:
            assert r["selected"]["consensus"] == r["selected"]["both_hit"]
    data["answers"].reverse()
    with pytest.raises(ValueError, match="prompt"):
        f.audit(data, *inputs)
    data["answers"].pop()
    with pytest.raises(ValueError, match="incomplete"):
        f.audit(data, *inputs)


def test_changed_panel_fails_before_model_and_scoring(tmp_path):
    p = tmp_path / "input.json"
    p.write_text("{}")
    with pytest.raises(ValueError, match="frozen"):
        f.load_panel(p)


def test_one_bounded_structured_answer_without_live_credentials():
    calls = []

    def choose(messages, info):
        calls.append(messages)
        return ModelResponse(parts=[ToolCallPart("choose", {"choice": "Y", "evidence": "skew"})])

    result = asyncio.run(f.request(FunctionModel(choose), "test"))
    assert len(calls) == 1
    assert result["choice"] == {"choice": "Y", "evidence": "skew"}
    assert result["prompt_sha256"] == f.digest("test")


def test_original_run_is_frozen_and_all_repeats_reproduce(inputs):
    from copperloop.eco.paired import consistency as c

    _, cards, refs, stats = inputs
    first = load("referee/summary.json")
    assert f.digest(first) == c.FIRST
    data = load("consistency/summary.json")
    result = c.audit(data, first, cards, refs, stats)
    assert result == load("consistency/statistics.json")
    assert result["comparisons"] == {"paired": 27, "within": 54, "between": 81}
    assert [result["totals"][k] for k in ("within", "between", "paired")] == [2, 42, 14]
    assert result["scores"][0] == load("referee/statistics.json")["totals"]
    data["answers"][1]["slot"] = data["answers"][0]["slot"]
    with pytest.raises(ValueError, match="presentation order"):
        c.assemble(data, first, cards)


def test_four_presentations_on_the_same_anonymous_decisions(inputs):
    from copperloop.eco.paired import factorial as trial

    _, cards, refs, stats = inputs
    first = load("referee/summary.json")
    data = load("factorial/summary.json")
    summary = trial.audit(data, first, cards, refs, stats)
    assert summary == load("factorial/statistics.json")
    assert [r["passed"] for r in summary["scores"]] == [62, 73, 76, 70]
    assert (summary["relabel"], summary["reorder"]) == (2, 6)
    assert summary["kinds"] == dict(strategy=5, mixed=2, position=2)
    data["answers"] = first["answers"]
    with pytest.raises(ValueError, match="option order"):
        trial.audit(data, first, cards, refs, stats)
