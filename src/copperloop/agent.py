"""Pydantic AI + real MCP over stdio. Only the planner is replaced in demo mode."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

from fastmcp.client.transports import StdioTransport
from pydantic_ai import Agent, DeferredToolRequests, DeferredToolResults, UsageLimits
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import (
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import FunctionModel

from .board import Pour

INSTRUCTIONS = """You are the planner in a KiCad PCB experiment. Use the three provided tools
sequentially, one per turn. Inspect the PCB first. If it supports the requested operation, preview
the GND zone with the requested parameters in millimetres, then request apply_zone. If the
operation is not supported, explain why and stop. Never invent approval or verification results.
After a successful write, stop calling tools. An independent process will refill and check the board."""


def replay(plan: Pour) -> FunctionModel:
    """A predictable test double. Does not parse or claim to understand natural language."""

    def next_turn(messages, info):
        returns = [p for msg in messages for p in msg.parts if isinstance(p, ToolReturnPart)]
        steps = [
            ToolCallPart("inspect_pcb", {}),
            ToolCallPart("preview_zone", plan.model_dump()),
            ToolCallPart("apply_zone", {}),
        ]
        if len(returns) >= len(steps):
            return ModelResponse(parts=[TextPart("Handing off to the board verifier.")])
        return ModelResponse(parts=[steps[len(returns)]])

    return FunctionModel(next_turn, model_name="scripted-demo")


def save_trace(run, messages):
    """Keep tool evidence only. Do not record hidden reasoning, prompts or credentials."""
    trace = []
    for msg in messages:
        for part in msg.parts:
            if isinstance(part, ToolCallPart):
                trace.append({"tool": part.tool_name, "args": part.args_as_dict()})
            if isinstance(part, ToolReturnPart):
                trace.append(
                    {"tool": part.tool_name, "outcome": part.outcome, "result": part.content}
                )
    (run / "trace.json").write_text(json.dumps(trace, indent=2, default=str), encoding="utf-8")


async def execute(run: Path, task: str, goal: Pour, model, approve: Callable[[Pour], bool]):
    worker = StdioTransport(
        sys.executable,
        ["-m", "copperloop.server", str(run.resolve())],
        keep_alive=False,
    )
    server = MCPToolset(worker, init_timeout=20, read_timeout=30)
    tools = server.approval_required(lambda ctx, tool, args: tool.name == "apply_zone")
    agent = Agent(
        model,
        toolsets=[tools],
        instructions=INSTRUCTIONS,
        output_type=[str, DeferredToolRequests],
        retries=2,
    )
    limits = UsageLimits(request_limit=8, tool_calls_limit=10)
    async with agent:
        result = await agent.run(task, usage_limits=limits)
        save_trace(run, result.all_messages())
        if not isinstance(result.output, DeferredToolRequests):
            raise RuntimeError(f"No edit requested. Planner response: {result.output}")
        pending = result.output.approvals
        if len(pending) != 1 or pending[0].tool_name != "apply_zone":
            raise ValueError("Expected exactly one pending apply_zone call")
        proposal = run / "proposal.json"
        if not proposal.is_file():
            raise ValueError("Cannot approve an edit without a preview")
        preview = Pour.model_validate_json(proposal.read_bytes())
        if preview != goal:
            raise ValueError(f"Preview conflicts with the requested goal: {preview}")
        if not approve(preview):
            return False
        (run / "approved.json").write_text(preview.model_dump_json(indent=2), encoding="utf-8")
        result = await agent.run(
            message_history=result.all_messages(),
            usage=result.usage,
            usage_limits=limits,
            deferred_tool_results=DeferredToolResults(approvals={pending[0].tool_call_id: True}),
        )
        save_trace(run, result.all_messages())
        if isinstance(result.output, DeferredToolRequests):
            raise RuntimeError("Second write request refused")
    if not (run / "after.kicad_pcb").is_file():
        raise ValueError("No candidate produced")
    return True
