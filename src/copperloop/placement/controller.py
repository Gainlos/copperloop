"""Direct-coordinate planners. No strategy receives source poses or reference lengths."""

import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from ..competition.controller import run_planner
from .dataset import LIMIT, Goal, Plan
from .search import plans, solve_goal

COOPERATIVE = ("adaptive", "hybrid")
LIVE = ("agent", "hybrid")
MODES = ("pack", "search", "adaptive", "agent", "hybrid")

SOLVER_INSTRUCTIONS = """Call inspect_placement once, then solve_placement with a goal.
You choose search objectives and optional tighter targets. The solver alone chooses legal positions
and rotations. shortest minimizes total straight pad spans, minimax the worst span, balanced also
penalizes span mismatch. Use span_cap_mm for an optional common span target, balance_mm for a
desired span difference. These preferences can never relax acceptance limits. First use global
(0.25 mm grid and four rotations). After a failed probe, examine route_mm, route_delta and checks.
If lengths mismatch, try balanced with a tighter balance_mm and scope refine. refine keeps rotations
and searches within 0.25 mm of the last placement at 0.025 mm steps. Global can change orientation.
Use one tool at a time, at most three submissions. Stop on pass or no remaining attempts."""

INSTRUCTIONS = """Complete the PCB placement. Call inspect_placement once and place_components
with all movable references in one list. Submit absolute footprint centers x,y in mm and angle in degrees.
Coordinates increase right and down. Size and pad offsets are at 0 degrees. A 90 degree turn maps
(dx,dy) to (dy,-dx), 180 negates both, 270 maps to (-dy,dx). Swap width and height for 90/270.
Whole rectangles must fit in [xmin,ymin,xmax,ymax], clear fixed obstacle polygons and not overlap
each other. Fixed anchor pads can lie outside the window. Aim for short pin-to-target distances,
respect max_span and any max_span_delta between distances. KiCad and a fixed router check max_route
for each complete net and max_route_delta if specified. A null limit is inactive.
If a check fails use measurements to correct the placement, up to three complete submissions.
Each uses a fresh input. Stop when passed or remaining is zero. Call one tool at a time."""


def baseline(mode):
    choices = []

    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_placement", {})
        elif mode == "adaptive":
            if len(replies) > 1 and not replies[-1]["remaining"]:
                part = TextPart("Finished.")
            else:
                view = replies[0]
                balanced = view["max_span_delta"] is not None or view["max_route_delta"] is not None
                goal = Goal(
                    objective="balanced" if balanced else "shortest",
                    scope="global" if len(replies) == 1 else "refine",
                    balance_mm=0 if balanced and len(replies) > 1 else None,
                )
                part = ToolCallPart("solve_placement", {"goal": goal.model_dump(mode="json")})
        else:
            if len(replies) == 1:
                choices.extend(plans(replies[0], mode))
            if not choices or not replies[-1].get("remaining", LIMIT):
                part = TextPart("Finished.")
            else:
                part = ToolCallPart("place_components", choices.pop(0).model_dump(mode="json"))
        return ModelResponse(parts=[part])

    return FunctionModel(step, model_name=f"placement-{mode}")


def feedback(record, remaining):
    data = {k: v for k, v in record.items() if k not in ("probe", "score")}
    probe = record["probe"]
    if probe:
        data["route_mm"] = {
            n: v["length_mm"] if v["connected"] else None for n, v in probe["nets"].items()
        }
        data["route_delta"] = probe["delta"]
    return {**data, "remaining": remaining}


def submit_goal(problem, folder, goal, history):
    plan = solve_goal(problem.view, goal, history)
    record = problem.submit(folder, plan)
    record["goal"] = goal.model_dump(mode="json")
    return record


async def execute(folder, problem, mode, model):
    path = folder / "observation.json"
    path.write_text(json.dumps(problem.view, indent=2) + "\n", encoding="utf-8")
    cooperative = mode in COOPERATIVE
    tool = "solve_placement" if cooperative else "place_components"
    inspected = False
    records = []

    def remaining():
        return 0 if records and records[-1]["passed"] else LIMIT - len(records)

    def allowed(name):
        return remaining() > 0 and name == (tool if inspected else "inspect_placement")

    async def process(ctx, call_tool, name, args):
        nonlocal inspected
        if not allowed(name):
            return {"stop": True}
        data = await call_tool(name, args)
        if name == "inspect_placement":
            inspected = True
            return data
        dest = folder / f"{len(records) + 1:02}"
        if cooperative:
            goal = Goal.model_validate(data)
            if goal != Goal.model_validate(args["goal"]):
                raise ValueError("MCP worker changed search goal")
            record = submit_goal(problem, dest, goal, records)
        else:
            plan = Plan.model_validate(data)
            if plan != Plan.model_validate(args):
                raise ValueError("MCP worker changed placement")
            record = problem.submit(dest, plan)
        records.append(record)
        return feedback(record, remaining())

    return await run_planner(
        folder,
        records,
        model,
        baseline(mode),
        SOLVER_INSTRUCTIONS if cooperative else INSTRUCTIONS,
        problem.task.prompt,
        ["copperloop.placement.server", str(path.resolve())],
        allowed,
        process,
    )
