"""Pydantic AI and MCP use an actual subprocess. No credentials or KiCad needed."""

import asyncio
import json

import pytest
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import FunctionModel

from copperloop.agent import execute, replay, save_trace
from copperloop.board import Pour
from copperloop.experiment import Task

FRONT = Pour()
BACK = Pour(layer="B.Cu")
BOTH = Task(plans=(FRONT, BACK))
pytestmark = pytest.mark.usefixtures("fake_kicad")


def test_tool_retries_do_not_export_retry_text(tmp_path):
    messages = [
        ModelRequest(
            parts=[
                RetryPromptPart(content="private details", tool_name="choose_placement"),
                RetryPromptPart(content="other private details"),
            ]
        )
    ]
    save_trace(tmp_path, messages)
    assert json.loads((tmp_path / "trace.json").read_bytes()) == [
        {"tool": "choose_placement", "outcome": "retry", "result": None}
    ]


@pytest.mark.parametrize("approval", [True, False])
def test_deferred_approval(bare, approval):
    folder = bare.parent
    before = bare.read_bytes()
    calls = []

    def decide(plan):
        calls.append(plan)
        assert not (folder / "attempts").exists()
        return approval

    task = Task(plans=(BACK,))
    result = asyncio.run(execute(folder, "test", task, replay(task), decide))
    assert bool(result) is approval and calls == [BACK]
    assert bare.read_bytes() == before
    assert (folder / "attempts/01/after.kicad_pcb").exists() is approval
    trace = json.loads((folder / "trace.json").read_text())
    tools = [item["tool"] for item in trace if item.get("outcome") == "success"]
    assert tools == ["inspect_pcb", "preview_zone"] + (["apply_zone"] if approval else [])


def test_retry_requires_new_approval_and_retains_first_grade(bare):
    choices = []

    def approve(plan):
        choices.append(plan)
        return len(choices) == 1

    result = asyncio.run(execute(bare.parent, "test", BOTH, replay(BOTH), approve))
    assert result is None and choices == [FRONT, BACK]
    grade = json.loads((bare.parent / "attempts/01/grade.json").read_text())
    assert grade["failed_checks"] == ["minimum_coverage"]
    assert not (bare.parent / "attempts/02").exists()
    assert not (bare.parent / "approved.json").exists()


def test_invalid_and_duplicate_plans_are_returned_to_model_for_correction(bare):
    steps = iter(
        [
            ToolCallPart("inspect_pcb", {}),
            ToolCallPart("preview_zone", Pour(clearance_mm=0.7).model_dump()),
            ToolCallPart("preview_zone", FRONT.model_dump()),
            ToolCallPart("apply_zone", {}),
            ToolCallPart("preview_zone", FRONT.model_dump()),
            ToolCallPart("preview_zone", BACK.model_dump()),
            ToolCallPart("apply_zone", {}),
            TextPart("Finished."),
        ]
    )

    def next_turn(messages, info):
        return ModelResponse(parts=[next(steps)])

    approvals = []
    result = asyncio.run(
        execute(
            bare.parent,
            "test",
            BOTH,
            FunctionModel(next_turn),
            lambda plan: approvals.append(plan) is None,
        )
    )
    assert approvals == [FRONT, BACK]
    assert [a["grade"]["coverage_pct"] for a in result["attempts"]] == [60, 100]
    assert result["usage"]["requests"] == 8


def test_model_claim_cannot_override_failure(bare):
    steps = iter(
        [
            ToolCallPart("inspect_pcb", {}),
            ToolCallPart("preview_zone", FRONT.model_dump()),
            ToolCallPart("apply_zone", {}),
            TextPart("Verified 100% success. Sensitive text."),
        ]
    )

    def claim(messages, info):
        return ModelResponse(parts=[next(steps)])

    result = asyncio.run(execute(bare.parent, "test", BOTH, FunctionModel(claim), lambda _: True))
    assert not result["attempts"][0]["grade"]["passed"]
    assert "Sensitive text" not in (bare.parent / "trace.json").read_text()


def test_locked_layer_and_spent_budget_are_host_constraints():
    with pytest.raises(ValueError, match="conflicts"):
        Task(plans=(FRONT,)).validate_preview(BACK, [])
    task = Task(plans=(FRONT, BACK), max_attempts=1)
    attempts = [{"plan": FRONT.model_dump(), "grade": {"passed": False}}]
    with pytest.raises(ValueError, match="budget"):
        task.validate_preview(BACK, attempts)
