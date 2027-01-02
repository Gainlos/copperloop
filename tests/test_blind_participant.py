"""Tool flow with simulated responses only. Never contact a provider."""

import asyncio
import json

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from copperloop.blind import baselines, kit, participant
from copperloop.blind.workorder import DEV

META = dict(provider="offline", model="script", api_protocol="function", reasoning_effort="none")


def test_propose_inspect_and_change(tmp_path):
    first = baselines.choose(DEV, "fixed")
    final = baselines.choose(DEV, "search")

    def step(messages, info):
        assert "H01" not in str(messages)
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart("preview_design", {"design": first})])
        feedback = messages[-1].parts[0].content
        assert any(not row["inside"] for row in feedback["estimate"])
        assert feedback["copper"] == "unchecked"
        return ModelResponse(parts=[ToolCallPart("submit_design", final)])

    out = tmp_path / "agent"
    result = asyncio.run(participant.run(DEV, out, lambda: FunctionModel(step), META, offline=True))
    assert result["status"] == "delivered", result
    assert result["requests"] == 2 and result["input_tokens"] is None
    assert set(result["submitted"]) == set(kit.FILES)
    assert json.loads((out / "delivery/design.json").read_bytes()) == final
    assert len(result["tools"]) == 2


@pytest.mark.parametrize("scenario", ["quota", "api", "invalid"])
def test_failed_session_never_exports_or_leaks(tmp_path, scenario):
    first = baselines.choose(DEV, "fixed")

    def step(messages, info):
        if scenario == "api":
            raise RuntimeError("secret payload")
        if scenario == "invalid":
            return ModelResponse(
                parts=[ToolCallPart("submit_design", first | {"bom": {"R1": "999"}})]
            )
        return ModelResponse(parts=[ToolCallPart("preview_design", {"design": first})])

    out = tmp_path / scenario
    result = asyncio.run(participant.run(DEV, out, lambda: FunctionModel(step), META, offline=True))
    assert (
        result["status"]
        == {"quota": "budget_exhausted", "api": "runtime_error", "invalid": "invalid_submission"}[
            scenario
        ]
    ), result
    assert "secret payload" not in (out / "trial.json").read_text()
    assert not (out / "delivery").exists()
