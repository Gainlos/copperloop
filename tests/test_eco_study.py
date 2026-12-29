import asyncio
import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from copperloop.cli import main
from copperloop.eco import planner, study
from copperloop.eco.dataset import ORDERS
from copperloop.eco.study_report import audit, contrast, decision_key, summarize

DOC = Path(__file__).resolve().parents[1] / "docs/eco/study"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


def test_block_order():
    keys = list(ORDERS)
    schedule = list(study.schedule(keys, 4))
    assert len(schedule) == len(set(schedule)) == 144
    for key in keys:
        arms = [arm for k, _, arm in schedule if k == key]
        for slot in range(4):
            assert set(arms[slot::4]) == set(study.ARMS)


def test_assignment_hidden_before_first_submission():
    assert study.instructions("base") == study.instructions("feedback")
    assert study.instructions("both") == study.instructions("skill")
    assert study.SKILL in study.instructions("skill")
    assert study.SKILL not in study.instructions("base")
    assert all(key not in study.SKILL for key in ORDERS)


@pytest.mark.parametrize("arm", study.ARMS)
def test_visible_feedback(tmp_path, monkeypatch, arm):
    # Send real MCP requests with recorded E09 decisions and a simulated host grade.
    row = json.loads((DOC.parent / "agent/summary.json").read_bytes())["rows"][-1]
    attempts = row["attempts"]
    view = row["observation"]
    planner.write(tmp_path / "observation.json", view)
    received = []

    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_eco", {})
        else:
            if len(replies) > 1:
                received.append(replies[-1])
            if len(replies) > len(attempts):
                part = TextPart("done")
            else:
                part = ToolCallPart(
                    "submit_eco", {"decision": attempts[len(replies) - 1]["decision"]}
                )
        return ModelResponse(parts=[part])

    def measure(before, order, choice, path):
        path.mkdir()
        return attempts[int(path.name) - 1]

    monkeypatch.setattr(planner, "measure", measure)
    records, error, _ = asyncio.run(
        planner.execute(
            tmp_path,
            None,
            ORDERS["E09"],
            view,
            FunctionModel(step),
            instructions=study.instructions(arm),
            diagnostics=study.detailed(arm),
        )
    )
    assert not error and records == attempts
    assert [r["remaining"] for r in received] == [2, 1, 0]
    if arm in ("base", "skill"):
        assert all(set(r) == {"passed", "remaining"} for r in received)
    else:
        assert received[0]["failed"] == ["conflict"]
        assert "extension" in received[1]["issue"]
        assert received[-1]["score"] > 0


def test_checked_archive(tmp_path, monkeypatch):
    data = archive()
    assert len(data["rows"]) == 144
    stats = audit(data)
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    for group in stats["arms"].values():
        assert group["n"] == 36
        assert (
            group["passed"] == group["repairs"] + group["reviews"] == sum(group["cases"].values())
        )
        assert group["reviews"] + group["false_reviews"] == group["review_requests"]
        assert group["agreement"] == group["agreement_passed"] + group["agreement_failed"]
        assert group["tokens"] == group["input_tokens"] + group["output_tokens"]
    monkeypatch.setattr(study, "live_model", lambda *a, **kw: pytest.fail("Unexpected live call"))
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    assert "__DATA__" not in next(tmp_path.glob("bench-*/index.html")).read_text()


@pytest.mark.parametrize("field", ["missing", "repeat", "arm", "skill", "leak", "grade", "token"])
def test_invalid_study(field):
    data = archive()
    row = data["rows"][0]
    if field == "missing":
        data["rows"].pop()
    if field == "repeat":
        row["repeat"] = 2
    if field == "arm":
        row["arm"] = "feedback"
    if field == "skill":
        data["design"]["skill"] += " extra"
    if field == "leak":
        row["replies"][0]["failed"] = ["locality"]
    if field == "grade":
        next(t["grade"] for t in row["attempts"] if t["grade"])["score"] = 999
    if field == "token":
        row["usage"]["input_tokens"] = -1
    with pytest.raises(ValueError):
        audit(data)


def test_no_submission_and_order_sensitive_agreement():
    x = archive()["rows"][0]
    x.update(attempts=[], replies=[], error="NoSubmission")
    result = summarize([x])
    assert result["pairs"] == result["passed"] == result["first"] == 0
    assert result["errors"] == result["n"] == 1
    assert contrast([x], [x])["ties"] == 1
    a = {
        "decision": {
            "edits": [{"action": "reroute", "net": n} for n in ("a", "b")],
            "review_net": None,
        }
    }
    b = deepcopy(a)
    b["decision"]["edits"].reverse()
    assert decision_key(a) != decision_key(b)
    a["decision"]["edits"][0]["action"] = b["decision"]["edits"][1]["action"] = "keep"
    assert decision_key(a) == decision_key(b)


def test_deduplicated_replay_still_compares_each_run(monkeypatch, tmp_path):
    (tmp_path / "E02").mkdir()
    (tmp_path / "different" / "E02").mkdir(parents=True)
    row = next(
        r
        for r in archive()["rows"]
        if r["case"] == "E02" and len(r["attempts"]) == 1 and r["attempts"][0]["grade"]
    )

    def measure(before, order, choice, path):
        path.mkdir()
        return row["attempts"][0]

    monkeypatch.setattr(planner, "measure", measure)
    assert study.replay_case(tmp_path, "E02", [row, row]) == 1
    changed = deepcopy(row)
    changed["attempts"][0]["grade"]["score"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        study.replay_case(tmp_path / "different", "E02", [row, changed])


def test_study_requires_explicit_key(monkeypatch, tmp_path):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert main(["eco", "study", "--case", "E01", "--out", str(tmp_path)]) == 2
