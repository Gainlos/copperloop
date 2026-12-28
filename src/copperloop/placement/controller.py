"""Coordinate and solver-based planners. No strategy receives source poses or reference lengths."""

import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from ..competition.controller import run_planner
from .dataset import LIMIT, Goal, JointGoal, Plan, TradeGoal, goal_model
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


JOINT_INSTRUCTIONS = """Call inspect_placement, then solve_group with a goal. You direct a joint
beam search. The solver chooses all positions and rotations. Several pin pairs may share a net.
Each pair has its own max_span, and max_route limits the entire routed tree once. All must pass.
Use objective shortest to minimize total pad distances, minimax to reduce the worst distance,
or balanced to penalize differences. span_cap_mm and balance_mm are optional tighter preferences.
Use scope global first. The first array may name zero or more movable references to prioritize.
Earlier components consume space. The solver delays a component until a linked pin is anchored.
After feedback, consider a new global search prioritizing parts on failed links or nets, including
their neighbors. For small errors refine explores within 0.25 mm at fixed rotations. The grading
order never changes. Use one tool at a time, at most three proposals. Stop on pass or no attempts."""


TRADE_INSTRUCTIONS = """Call inspect_placement, then solve_tradeoff with a goal.
Read trade.weights and trade.zero_full [zero credit, full credit] for each metric. Minimize
the bounding area of all moving courtyards, total routed wire and crowded length (mm of
centerlines within 1 mm of another net). Maximize minimum switch-to-feedback courtyard gap.
The host fixes weights. It awards zero if any original span, whole-net route budget,
geometry or DRC check fails. Reach trade.target points. You control the solver, never poses.
Use shortest for total pad span, balanced to include span mismatch or minimax for the worst span.
Tune three independent coefficients 0 to 5 (default zero) added to that span cost:
compact penalizes area / 10, separate rewards gap up to 5 mm, spread penalizes shortfalls
below 2 mm between pads on different nets as a proxy for crowding. These are search aids.
The first array can prioritize moving parts. The existing order places any filter early.
Start global. React to measured losses and failed links by changing coefficients or order.
Refine keeps angles within a local 0.25 mm neighborhood. At most three submissions, one at
a time. The host retains the best feasible result. Stop on pass or no remaining attempts."""


def joint_feedback(view, record, remaining):
    """Report failing pairs and whole trees separately, without reference placements."""
    failed = []
    for link, s in zip(view["links"], record["spans"], strict=True):
        if s["span"] > link["max_span"]:
            failed.append(
                dict(pin=link["pin"], target=link["target"], span=s["span"], limit=link["max_span"])
            )
    limits = {link["net"]: link["max_route"] for link in view["links"]}
    probe = record["probe"]
    blocked = {}
    if probe:
        for name, net in probe["nets"].items():
            if not net["within_limit"] or not net["valid"]:
                blocked[name] = dict(
                    length=net["length_mm"] if net["connected"] else None, limit=limits[name]
                )
    return dict(
        passed=record["passed"],
        plan=record["plan"],
        goal=record.get("goal"),
        issues=record["issues"],
        checks=record["checks"],
        failed_pairs=failed,
        failed_nets=blocked,
        **(
            {
                "quality": {k: record["trade"][k] for k in ("raw", "closest", "points", "feasible")}
                | {"score": record["score"]}
            }
            if "trade" in record
            else {}
        ),
        remaining=remaining,
    )


def rule_goal(view, prior):
    """Reorder the connected subgraph implicated by measured failures."""
    priority = []
    if prior:
        for item in sorted(prior["failed_pairs"], key=lambda x: x["limit"] - x["span"]):
            priority.extend([item["pin"], item["target"]])
        for link in view["links"]:
            if link["net"] in prior["failed_nets"]:
                priority.extend([link["pin"], link["target"]])
    names = [p.split(".")[0] for p in priority]
    first = list(dict.fromkeys(n for n in names if n in view["moving"]))
    repeated = prior and prior.get("goal") is not None and first == prior["goal"]["first"]
    return JointGoal(objective="shortest", scope="refine" if repeated else "global", first=first)


def trade_rule(view, prior):
    """Follow the highest-weight metric, then strengthen it or repair a failed group."""
    dominant = max(view["trade"]["weights"], key=view["trade"]["weights"].get)
    goal = rule_goal(view, prior)
    attempt = LIMIT - prior["remaining"] if prior else 0
    repair = bool(prior and not prior["quality"]["feasible"])
    scope = "refine" if attempt == 2 and not repair else "global"
    knob = "compact" if dominant == "area" else "separate"
    return TradeGoal(
        objective="shortest",
        scope=scope,
        first=goal.first,
        **{knob: 1 if not attempt or repair else 3},
    )


def baseline(mode):
    choices = []

    def step(messages, info):
        replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            part = ToolCallPart("inspect_placement", {})
        elif mode == "adaptive":
            if len(replies) > 1 and not replies[-1]["remaining"]:
                part = TextPart("Finished.")
            elif "trade" in replies[0]:
                goal = trade_rule(replies[0], replies[-1] if len(replies) > 1 else None)
                part = ToolCallPart("solve_tradeoff", {"goal": goal.model_dump(mode="json")})
            elif len(replies[0]["moving"]) > 2:
                goal = rule_goal(replies[0], replies[-1] if len(replies) > 1 else None)
                part = ToolCallPart("solve_group", {"goal": goal.model_dump(mode="json")})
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
    if isinstance(goal, JointGoal):
        from .joint import placement_order

        record["order"] = placement_order(problem.view, "search", goal)
    return record


async def execute(folder, problem, mode, model, *, recover=False, select=False, guard=False):
    from .repair import diagnose, submit_repair

    if sum((recover, select, guard)) > 1:
        raise ValueError("Choose only one recovery mode")
    if select or guard:
        from .selector import decide, submit_selected, training_for
    if (recover or select or guard) and (mode not in COOPERATIVE or "trade" not in problem.view):
        raise ValueError("Recovery requires cooperative trade-off search")
    path = folder / "observation.json"
    path.write_text(json.dumps(problem.view, indent=2) + "\n", encoding="utf-8")
    cooperative = mode in COOPERATIVE
    group = len(problem.view["moving"]) > 2
    trade = "trade" in problem.view
    goal_type = TradeGoal if trade else goal_model(problem.task.id)
    tool = "place_components"
    instructions = INSTRUCTIONS
    if cooperative:
        if trade:
            tool, instructions = "solve_tradeoff", TRADE_INSTRUCTIONS
        elif group:
            tool, instructions = "solve_group", JOINT_INSTRUCTIONS
        else:
            tool, instructions = "solve_placement", SOLVER_INSTRUCTIONS
    elif trade:
        instructions += " Follow trade.weights as well as hard limits. trade.zero_full lists zero and full credit values. Minimize area, trial wire and crowded wire within 1 mm of another net. Maximize switch-to-feedback courtyard gap. Reach trade.target points."
    if trade and problem.task.board != "stm32":
        instructions = instructions.replace("switch-to-feedback", "between-group").replace(
            "The existing order places any filter early.", ""
        )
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
            goal = goal_type.model_validate(data)
            if goal != goal_type.model_validate(args["goal"]):
                raise ValueError("MCP worker changed search goal")
            if (select or guard) and records:
                record = submit_selected(problem, dest, goal, records, guard=guard)
            else:
                submit = submit_repair if recover and records else submit_goal
                record = submit(problem, dest, goal, records)
        else:
            plan = Plan.model_validate(data)
            if plan != Plan.model_validate(args):
                raise ValueError("MCP worker changed placement")
            record = problem.submit(dest, plan)
        records.append(record)
        if group:
            reply = joint_feedback(problem.view, record, remaining())
            if recover and remaining():
                summary = diagnose(problem.view, records)
                previous = records[summary["anchor"] - 1]
                reply["recovery"] = dict(
                    **summary,
                    anchor_score=previous["score"],
                    anchor_metrics=previous["trade"]["raw"],
                    policy="The host splits one beam between your guided goal and a restart. "
                    "Choose objective, coefficients and priority. Scope is local at the best "
                    "anchor for refine, otherwise global. Avoid repeating failed net approaches. "
                    "For an overlong link try minimax. Only one layout will be measured.",
                )
            if (select or guard) and remaining():
                reply["selection"] = decide(
                    training_for(problem.task.board), problem.view, records, guard=guard
                )
                reply["policy"] = (
                    "Host chooses recovery scope and beam allocation. Choose objective, coefficients and priority."
                )
            if "repair" in record:
                reply["chosen_branch"] = record["repair"]["chosen"]
            return reply
        return feedback(record, remaining())

    return await run_planner(
        folder,
        records,
        model,
        baseline(mode),
        instructions,
        problem.task.prompt,
        ["copperloop.placement.server", str(path.resolve())],
        allowed,
        process,
        token_limit=26000 if trade else 18000,
    )
