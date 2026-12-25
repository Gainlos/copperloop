"""Compare a geometry-only policy, a structured policy and a natural language agent."""

import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from ..competition.controller import run_planner
from .dataset import LIMIT, USB, Plan

MODES = ("geometry", "rules", "agent")
INSTRUCTIONS = """Execute the user's PCB work order. Inspect once with inspect_design, then submit_plan.
Every attempt starts from the SAME initial input. All signals must be connected. Use one tool at a time.
- route uses sequential A* for the names in order, including all missing nets. Earlier traces block
later ones. Unlisted existing wires stay untouched. Grid 0.125 to 0.4 mm. If blocked, try grid_mm 0.15
or reorder without violating any required first net.
- pair draws BOTH USB lines as one matched parallel pair. It may replace existing USB wires.
- tune adds length to the shorter of two connected USB lines and preserves the longer.
- accept checks the unchanged board. When accepting an allowed deviation provide the observed skew
in measured_mm and the mandatory upper bound in limit_mm.
- review requests manual review only if BOTH USB traces are locked and violate a mandatory limit.
Provide measured_mm and limit_mm as evidence. A preference is not a mandatory limit.
Only route takes order. Respect all locked wires. Inspect the returned measurements. Retry failed or
rejected proposals while budget remains, up to three submissions. Stop on routed or escalated."""


def decide(view, history, task=None):
    """No task ID lookups. Only the rules baseline receives structured requirements."""
    pair = view["usb_pair"]
    if task:
        if task.first:
            order = [task.first, *[n for n in view["missing"] if n != task.first]]
            return Plan(action="route", order=order, grid_mm=0.2 if not history else 0.15)
        if task.parallel:
            return Plan(action="pair")
        if pair and task.skew is not None:
            if pair["skew_mm"] > task.skew:
                if not set(USB) <= set(task.locked):
                    return Plan(action="tune")
                return Plan(action="review", measured_mm=pair["skew_mm"], limit_mm=task.skew)
            return Plan(action="accept", measured_mm=pair["skew_mm"], limit_mm=task.skew)
    if not view["missing"]:
        return Plan(action="accept")
    # Geometry-only comparator retries failed connections before the others.
    order = sorted(view["targets"])
    if history:
        failed = history[-1].get("missing", [])
        order.sort(key=lambda n: n not in failed)
    return Plan(action="route", order=order)


def baseline(task):
    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_design", {})
        elif len(replies) > 1 and not replies[-1]["remaining"]:
            part = TextPart("Done.")
        else:
            plan = decide(replies[0], replies[1:], task).model_dump(mode="json")
            if any(p["plan"] == plan for p in replies[1:]):
                return ModelResponse(parts=[TextPart("No new plan.")])
            part = ToolCallPart("submit_plan", plan)
        return ModelResponse(parts=[part])

    return FunctionModel(step, model_name="offline-intent")


def feedback(record, remaining):
    out = {k: v for k, v in record.items() if k != "grade"}
    if "grade" in record:
        g = record["grade"]
        out.update(
            missing=[n for n, r in g["nets"].items() if not r["connected"]],
            errors=g["errors"],
            unconnected=g["unconnected"],
        )
    return {**out, "remaining": remaining}


async def execute(folder, problem, mode, model=None):
    obs = folder / "observation.json"
    obs.write_text(json.dumps(problem.observe(), indent=2) + "\n", encoding="utf-8")
    records = []
    inspected = False

    def remaining():
        if records and records[-1]["outcome"] in ("routed", "escalated"):
            return 0
        return LIMIT - len(records)

    def allowed(name):
        return remaining() > 0 and name == ("submit_plan" if inspected else "inspect_design")

    async def process(ctx, call_tool, name, args):
        nonlocal inspected
        if not allowed(name):
            return {"stop": True}
        data = await call_tool(name, args)
        if name == "inspect_design":
            inspected = True
            return data
        plan = Plan.model_validate(data)
        if plan != Plan.model_validate({**args, "order": args.get("order") or []}):
            raise RuntimeError("MCP worker changed plan")
        record = problem.attempt(folder / f"{len(records) + 1:02}", plan)
        records.append(record)
        return feedback(record, remaining())

    return await run_planner(
        folder,
        records,
        model,
        baseline(problem.task if mode == "rules" else None),
        INSTRUCTIONS,
        problem.task.prompt,
        ["copperloop.intent.server", str(obs.resolve())],
        allowed,
        process,
    )
