"""The same host-side controller grades both toolsets and the two offline baselines."""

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
from .board import Route
from .search import Policy

LIMIT = 3
INSTRUCTIONS = """You are routing one signal on a pinned PCB. Call inspect_routing first, then use
the available submission tool. Use only one tool at a time. Connect all named pad centers on layer
0 (front). Route only this net within the window. Layer 1 is back. If a front keepout exists you
must change to the back and return with vias clear of other copper. No crossing foreign copper.
Prefer short wires, few vias and bends. Inspect at most TWO obstacle windows in total.
Submit promptly, even with incomplete observations. Use grade feedback for repairs. The worker
uses a new copy for each submission. If the returned grade fails and attempts remain, revise and
resubmit the whole route. Never repeat a failed proposal. Stop after passing or exhausting attempts.
There are 3 submissions and 8 tool calls total. Summarize briefly."""


def scripted(mode):
    """Simple reproducible controls. No model access or reference coordinates."""

    def step(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_routing", {})
        elif len(replies) == 1:
            pins = replies[0].content["pins"]
            if mode == "astar":
                part = ToolCallPart("route_astar", {"order": list(pins)})
            else:
                # A deliberately naive direct baseline, a chain of pad centers.
                part = ToolCallPart("submit_paths", {"paths": [[[*xy, 0] for xy in pins.values()]]})
        else:
            part = TextPart("Baseline complete.")
        return ModelResponse(parts=[part])

    return FunctionModel(step, model_name="offline-routing")


def attempt(source, folder, verifier, result):
    if "rejected" in result:
        return {"rejected": result["rejected"]}
    route = Route.model_validate(result)
    proposal = route.model_dump(mode="json")
    candidate = folder / "after.kicad_pcb"
    try:
        route.write(source, candidate, verifier.case)
    except ValueError as exc:
        return {**proposal, "rejected": str(exc)}
    return {**proposal, "grade": verifier.measure(candidate)}


def feedback(record):
    if "rejected" in record:
        return {"passed": False, "reason": record["rejected"]}
    return {k: v for k, v in record["grade"].items() if k not in ("points", "copper", "diagnostic")}


async def execute(source, folder, verifier, mode, model=None):
    records = []
    inspected = False
    windows = 0
    calls = RunUsage()
    start = monotonic()
    error = None

    def done():
        return len(records) >= LIMIT or bool(records and records[-1].get("grade", {}).get("passed"))

    def allowed(name):
        if done():
            return False
        if not inspected:
            return name == "inspect_routing"
        return name != "inspect_routing" and (name != "inspect_window" or windows < 2)

    async def process(ctx, call_tool, name, args):
        nonlocal inspected, windows
        if not allowed(name):
            return {"stop": True}
        result = await call_tool(name, args)
        if name == "inspect_routing":
            inspected = True
            return result
        if name == "inspect_window":
            windows += 1
            return {**result, "windows_remaining": 2 - windows}
        path = folder / f"{len(records) + 1:02}"
        path.mkdir()
        record = attempt(source, path, verifier, result)
        if name == "route_astar":
            record["policy"] = Policy.model_validate(args).model_dump()
        records.append(record)
        return {**feedback(record), "remaining": 0 if done() else LIMIT - len(records)}

    worker = StdioTransport(
        sys.executable,
        ["-m", "copperloop.routing.server", str(source.resolve()), verifier.case.level, mode],
        keep_alive=False,
    )
    tools = MCPToolset(worker, init_timeout=20, read_timeout=30, process_tool_call=process)
    settings = {"timeout": 60, "max_tokens": 1800, "parallel_tool_calls": False}
    if getattr(model, "model_name", None) == "deepseek-flash":
        settings["extra_body"] = {"thinking": {"type": "disabled"}}
    agent = Agent(
        model or scripted(mode),
        instructions=INSTRUCTIONS,
        retries=2,
        model_settings=settings,
        toolsets=[tools.filtered(lambda ctx, tool: allowed(tool.name))],
    )
    with capture_run_messages() as messages:
        try:
            async with asyncio.timeout(150):
                with ToolManager.parallel_execution_mode("sequential"):
                    await agent.run(
                        "Restore the missing signal. Inspect and route it now.",
                        usage=calls,
                        usage_limits=UsageLimits(
                            request_limit=9, tool_calls_limit=8, total_tokens_limit=30000
                        ),
                    )
            if not records:
                error = "NoSubmission"
        except Exception as exc:
            # Preserve partial measurements, never publish raw provider messages.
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
    return dict(attempts=records, usage=usage, error=error)
