"""Tool-driven planning with human approval and feedback from KiCad."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path
from time import monotonic

from fastmcp.client.transports import StdioTransport
from pydantic_ai import (
    Agent,
    DeferredToolRequests,
    DeferredToolResults,
    ModelRetry,
    RunUsage,
    UsageLimits,
    capture_run_messages,
)
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import (
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.tool_manager import ToolManager

from .board import Pour, read_board
from .experiment import Task, record_attempt
from .planning.geometry import Layout
from .planning.objective import OpenTask
from .real.edit import Edit

INSTRUCTIONS = """You are the PCB planner. Use one tool at a time. Inspect the PCB first.
The task constraints returned by inspect_pcb are authoritative. Select an allowed plan
consistent with the user's intent, preview it, then call apply_zone to request review.
The operator alone can approve. Each approved attempt starts from the original board.
Examine the actual grade returned by apply_zone. If a check failed and attempts remain,
reconsider the plan based on the failed checks and measurements, preview a different
allowed plan and request review again. Never repeat a measured plan or relax constraints.
If passed, out of attempts, or the request conflicts with the task, stop. Summarize the
measured outcome honestly. Do not infer coverage from planned area or DRC alone."""


def density_choice(remaining: list[Pour], inspection: dict, preferred: str | None) -> Pour:
    """Prefer small clearances, then a requested side, then less signal routing."""
    areas = inspection["non_ground_track_area_estimate_mm2"]
    return min(remaining, key=lambda p: (p.clearance_mm, p.layer != preferred, areas[p.layer]))


def replay(task: Task, *, density: bool = False, smallest: bool = False) -> FunctionModel:
    """Deterministic offline fixture. Live runs never use this plan selection."""

    def next_turn(messages, info):
        returns = [p for msg in messages for p in msg.parts if isinstance(p, ToolReturnPart)]
        if not returns:
            call = ToolCallPart("inspect_pcb", {})
        elif returns[-1].tool_name == "preview_zone":
            call = ToolCallPart("apply_zone", {})
        else:
            attempts = [p.content for p in returns if p.tool_name == "apply_zone"]
            if not task.budget(attempts):
                return ModelResponse(parts=[TextPart("Replay complete.")])
            remaining = task.remaining(attempts)
            if density:
                plan = density_choice(remaining, returns[0].content, task.rubric.preferred_layer)
            elif smallest:
                plan = min(remaining, key=lambda p: p.clearance_mm)
            else:
                plan = remaining[0]
            call = ToolCallPart("preview_zone", plan.model_dump(mode="json"))
        return ModelResponse(parts=[call])

    return FunctionModel(next_turn, model_name="scripted-demo")


def save_trace(run, messages):
    """Record tools only, omitting prompts, model prose and hidden reasoning."""
    trace = []
    for msg in messages:
        for part in msg.parts:
            if isinstance(part, ToolCallPart):
                trace.append({"tool": part.tool_name, "args": part.args_as_dict()})
            if isinstance(part, RetryPromptPart) and part.tool_name:
                # A model retry may include provider text. Keep only the tool and outcome.
                trace.append({"tool": part.tool_name, "outcome": "retry", "result": None})
            if isinstance(part, ToolReturnPart):
                trace.append(
                    {"tool": part.tool_name, "outcome": part.outcome, "result": part.content}
                )
    (run / "trace.json").write_text(json.dumps(trace, indent=2, default=str), encoding="utf-8")


OPEN_INSTRUCTIONS = """You plan one connected rectangular ground pour on a real PCB. Use one tool at a time.
Call inspect_pcb first. Locate the component, then find_vias near its origin. An unfiltered query
can identify both the target GND via and the protected via. Use inspect_region to compare both
outer layers in one call. Aim for one region query per trial and proceed promptly to preview.
Choose your own coordinates and clearance in mm to 3 decimal places. All four corners must be within
radius_mm of the selected GND via. Keep the whole rectangle inside the board edge margin and within
the area limits. Choose a permitted outer layer. For a protected net measure the gap from the via rim.
Estimates cannot predict connected area. Preview your design with preview_zone, then call apply_zone
to request approval and measure it. Inspect the grade. If it failed and attempts remain, revise the
geometry, layer or clearance using the feedback. Each trial starts from the same input. Never repeat
a measured plan. Stop on pass or budget exhaustion and summarize the measured result honestly."""


async def execute(
    run: Path, prompt: str, task: Task | OpenTask, model, approve: Callable[[Pour | Edit], bool]
) -> dict | None:
    spatial = isinstance(task, OpenTask)
    layout = Layout(read_board(run / "before.kicad_pcb")) if spatial else None
    if spatial:
        task.targets(layout)
    kind = Edit if spatial else type(task.plans[0])
    real = kind is Edit
    attempts = []
    proposal = run / "proposal.json"
    review_seconds = 0.0
    start = monotonic()

    def validate(plan):
        if spatial:
            task.validate_preview(plan, attempts, layout)
        else:
            task.validate_preview(plan, attempts)

    async def process(ctx, call_tool, name, args):
        if name == "preview_zone":
            proposal.unlink(missing_ok=True)
            try:
                validate(kind.model_validate(args))
            except ValueError as exc:
                raise ModelRetry(str(exc)) from exc
        result = await call_tool(name, args)
        if name == "inspect_pcb":
            return {
                **result,
                "task": task.model_dump(exclude_none=True, exclude={"rubric"})
                if spatial
                else task.model_dump(),
            }
        if name != "apply_zone":
            return result
        plan = kind.model_validate(result["plan"])
        validate(plan)
        if result["attempt"] != len(attempts) + 1:
            raise RuntimeError("Unexpected attempt number")
        # The host measures the worker's saved file before returning control to the model.
        record = await asyncio.to_thread(record_attempt, run, task, attempts, plan)
        attempts.append(record)
        grade = record["grade"]
        metric = "window cleared" if real and plan.action == "cutout" else "fill"
        print(
            f"Attempt {len(attempts)} · {plan.layer} · {grade['coverage_pct']:.2f}% {metric} "
            f"(target {task.min_coverage:g}%) · " + (", ".join(record["failed_checks"]) or "PASS"),
            flush=True,
        )
        return record

    worker = StdioTransport(
        sys.executable,
        [
            "-m",
            "copperloop.server",
            str(run.resolve()),
            *(["--spatial"] if spatial else ["--real"] if real else []),
        ],
        keep_alive=False,
    )
    server = MCPToolset(worker, init_timeout=20, read_timeout=30, process_tool_call=process)
    tools = server.filtered(lambda ctx, tool: task.budget(attempts) > 0)
    agent = Agent(
        model,
        toolsets=[tools.approval_required(lambda ctx, tool, args: tool.name == "apply_zone")],
        instructions=OPEN_INSTRUCTIONS
        if spatial
        else INSTRUCTIONS
        + (
            " This is a real PCB. Use exactly one of the allowed edits. Clearance changes preserve "
            "zone boundaries. A cutout requires an empty window on every layer of the named zone. "
            "For a local pour choose the clearance to fill the requested rectangle and connect its via."
            if real
            else ""
        ),
        output_type=[str, DeferredToolRequests],
        model_settings={"timeout": 60, "max_tokens": 1600, "parallel_tool_calls": False},
        retries=2,
    )
    limits = UsageLimits(
        request_limit=20 if spatial else 14,
        tool_calls_limit=18 if spatial else 12,
        total_tokens_limit=40000,
    )
    usage = RunUsage()

    def usage_stats():
        return {
            "requests": usage.requests,
            "tool_calls": usage.tool_calls,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "elapsed_seconds": round(monotonic() - start - review_seconds, 2),
        }

    async def invoke(*args, **kwargs):
        with capture_run_messages() as messages:
            try:
                return await agent.run(*args, **kwargs, usage=usage, usage_limits=limits)
            except Exception:
                # Keep bounded tool evidence even if the provider or a usage limit stops the loop.
                # Never persist exception bodies, user prompts or reasoning.
                if messages:
                    save_trace(run, messages)
                if spatial:
                    (run / "partial.json").write_text(
                        json.dumps({"attempts": attempts, "usage": usage_stats()}, indent=2),
                        encoding="utf-8",
                    )
                raise

    with ToolManager.parallel_execution_mode("sequential"):
        async with agent:
            result = await invoke(prompt)
            save_trace(run, result.all_messages())
            while isinstance(result.output, DeferredToolRequests):
                pending = result.output.approvals
                if len(pending) != 1 or pending[0].tool_name != "apply_zone":
                    raise ValueError("Expected exactly one pending apply_zone call")
                if not proposal.is_file():
                    raise ValueError("Cannot approve an edit without a fresh preview")
                preview = kind.model_validate_json(proposal.read_bytes())
                validate(preview)
                review_start = monotonic()
                if not approve(preview):
                    return None
                review_seconds += monotonic() - review_start
                (run / "approved.json").write_text(
                    preview.model_dump_json(indent=2), encoding="utf-8"
                )
                result = await invoke(
                    message_history=result.all_messages(),
                    deferred_tool_results=DeferredToolResults(
                        approvals={pending[0].tool_call_id: True}
                    ),
                )
                save_trace(run, result.all_messages())
    if not attempts:
        raise RuntimeError("The planner stopped without producing a graded candidate.")
    return {"attempts": attempts, "usage": usage_stats()}
