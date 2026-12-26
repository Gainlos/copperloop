"""All planners go through the same MCP calls, bounded worker and host-side KiCad checks."""

import asyncio
import sys
from time import monotonic

from fastmcp.client.transports import StdioTransport
from pydantic_ai import Agent, RunUsage, UsageLimits, capture_run_messages
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.tool_manager import ToolManager

from ..agent import save_trace
from .engine import LIMIT

BASELINES = ("fixed", "longest", "promote", "selective")
INSTRUCTIONS = """Restore every missing signal on the same PCB with sequential A*. Call inspect_networks
first. Choose your own order for route_networks. Narrow channels are shared: earlier copper obstructs
later nets. Prioritize complete legal routing, then fewer removed routes and shorter paths.
The first order must contain ALL targets once. On failure examine the returned KiCad grade.
The conflicts map lists earlier routes obstructing each failed net's solo path. Submit a new order
including ALL missing nets, plus the blockers you choose to rip up and reroute. Put blocked nets
before their blockers. Omit previously routed nets you want to keep. Try selective rip-up when
possible. You may rip up all routes and change the order if necessary. Do not repeat a submission.
Use one tool at a time. Stop on pass or after three submissions. Reply briefly."""


def baseline(mode):
    """Single-pass alphabetical and longest-span controls, plus full and selective rip-up."""

    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_networks", {})
        elif len(replies) == 1:
            targets = replies[0]["targets"]
            order = sorted(targets)
            if mode == "longest":
                order.sort(key=lambda n: -targets[n]["span_mm"])
            part = ToolCallPart("route_networks", {"order": order})
        elif mode in ("promote", "selective") and replies[-1]["remaining"]:
            last = replies[-1]
            order = sorted(last["order"], key=lambda n: n not in last["missing"])
            if mode == "selective":
                blockers = {n for nets in last["conflicts"].values() for n in nets}
                order = last["missing"] + [n for n in sorted(blockers) if n not in last["missing"]]
            if not order or order in [r["order"] for r in replies[1:]]:
                return ModelResponse(parts=[TextPart("No new order.")])
            part = ToolCallPart("route_networks", {"order": order})
        else:
            part = TextPart("Done.")
        return ModelResponse(parts=[part])

    return FunctionModel(step, model_name=f"competition-{mode}")


def feedback(record, remaining):
    grade = record["grade"]
    missing = [n for n, v in grade["nets"].items() if not v["connected"]]
    return dict(
        order=record["order"],
        kept=record["kept"],
        ripped=record["ripped"],
        missing=missing,
        conflicts=record["conflicts"],
        checks=grade["checks"],
        passed=grade["passed"],
        errors=grade["errors"],
        unconnected=grade["unconnected"],
        score=grade["score"],
        remaining=remaining,
    )


async def execute(folder, verifier, mode, model=None):
    records = []
    inspected = False
    budget = 1 if mode in ("fixed", "longest") else LIMIT

    def remaining():
        if records and records[-1]["grade"]["passed"]:
            return 0
        return budget - len(records)

    def allowed(name):
        return remaining() > 0 and name == ("route_networks" if inspected else "inspect_networks")

    async def process(ctx, call_tool, name, args):
        nonlocal inspected
        if not allowed(name):
            return {"stop": True}
        proposal = await call_tool(name, args)
        if name == "inspect_networks":
            inspected = True
            return proposal
        if proposal["order"] != args["order"]:
            raise RuntimeError("MCP worker changed the submitted order")
        previous = records[-1]["paths"] if records else {}
        path = folder / f"{len(records) + 1:02}"
        record = verifier.measure(path, proposal, previous)
        records.append(record)
        return feedback(record, remaining())

    return await run_planner(
        folder,
        records,
        model,
        baseline(mode),
        INSTRUCTIONS,
        "Inspect and reconnect the signals.",
        ["copperloop.competition.server", str(verifier.source.resolve()), verifier.group.id],
        allowed,
        process,
    )


async def run_planner(
    folder,
    records,
    model,
    scripted,
    instructions,
    prompt,
    worker_args,
    allowed,
    process,
    *,
    token_limit=18000,
):
    """Shared bounded MCP transport, accounting and safe trace capture for PCB policies."""
    calls = RunUsage()
    start = monotonic()
    error = None
    worker = StdioTransport(sys.executable, ["-m", *worker_args], keep_alive=False)
    tools = MCPToolset(worker, init_timeout=20, read_timeout=45, process_tool_call=process)
    settings = {"timeout": 45, "max_tokens": 900, "parallel_tool_calls": False}
    if getattr(model, "model_name", None) == "deepseek-flash":
        settings["extra_body"] = {"thinking": {"type": "disabled"}}
    agent = Agent(
        model or scripted,
        instructions=instructions,
        model_settings=settings,
        toolsets=[tools.filtered(lambda ctx, t: allowed(t.name))],
        retries=2,
    )
    with capture_run_messages() as messages:
        try:
            async with asyncio.timeout(150):
                with ToolManager.parallel_execution_mode("sequential"):
                    await agent.run(
                        prompt,
                        usage=calls,
                        usage_limits=UsageLimits(
                            request_limit=7, tool_calls_limit=6, total_tokens_limit=token_limit
                        ),
                    )
            if not records:
                error = "NoSubmission"
        except Exception as exc:
            # Keep safe partial evidence. Provider errors and credentials never enter the report.
            error = type(exc).__name__
        finally:
            save_trace(folder, messages)
    usage = dict(
        requests=calls.requests,
        tool_calls=calls.tool_calls,
        input_tokens=calls.input_tokens if model else None,
        output_tokens=calls.output_tokens if model else None,
        elapsed_seconds=round(monotonic() - start, 2),
    )
    return records, error, usage
