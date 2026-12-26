"""The same MCP protocol, instructions and target budget for both history conditions."""

import json

from pydantic_ai import ModelRetry
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from ..competition.controller import run_planner
from .adaptive import AdaptivePool
from .controller import joint_feedback, trade_rule
from .dataset import LIMIT
from .memory import MIN_SEED_SCORE, Decision

OPENING = """Call inspect_placement, then rank_candidates exactly once. After that, call
choose_placement one decision at a time. You have up to three measured attempts. Stop on a pass
or zero remaining. The host retains the best feasible attempt, including earlier rounds.
"""
GUIDE = """Candidates have passed all hard checks. H means history from the opposite preference, T means
this trial. target_score uses the current weights. source_score is for context only. A frontier
candidate is non-dominated in the four raw measurements. The list updates after each attempt.
For a candidate meeting trade.target, use method reuse with its candidate_id and no goal. It
will be measured again. For a promising near miss use method refine with its candidate_id and
a goal with scope refine (fixed angles and a local 0.25 mm neighborhood). You may return to any
candidate. For a fresh search use method global with no candidate_id and a goal with scope global.
Do not submit a placement twice. No candidate is required to start a global search.
Read trade.weights and trade.zero_full for area, gap, wire and crowded length.
Any failed pad, net, geometry or DRC limit scores zero. The solver chooses all poses.
Use objective shortest for total pad distance, minimax for worst or balanced for mismatch.
Three optional coefficients range from 0 to 5. Compact penalizes area/10, separate rewards
switch-to-feedback clearance up to 5 mm and spread discourages pads on different nets
closer than 2 mm. Prefer changing one coefficient at a time. Preserve the default part order
unless a measured failure suggests prioritizing particular parts via first."""


INSTRUCTIONS = OPENING + GUIDE
ADAPTIVE_INSTRUCTIONS = (
    """Call inspect_placement first. You have up to three measured submissions.
History is optional. Review memory.status before deciding on each action.
For ready, retrieve_candidate can reveal a passing prior to reuse. For near, consider
retrieving a prior to refine or starting fresh. Weigh the new score, objective drop,
score gap and remaining budget. For too_far, empty or outperformed, start a global
search or refine your own candidate. You may defer retrieval until after a global
attempt. Retrieval is optional, at most once, and costs no placement.
Submit one decision at a time with choose_placement. A historical ID must be retrieved
first. Never copy a below-target score. Use refine on a near miss if promising.
If a transfer misses, that branch is retired. Call restart_search next with scope
global and parameters of your choice. The best measured score is retained.
Stop on pass or zero remaining.
"""
    + GUIDE
)


def rule(view, candidates, prior):
    target = view["trade"]["target"]
    best = candidates[0] if candidates else None
    if prior is None and best and best["target_score"] >= target:
        return Decision(method="reuse", candidate_id=best["id"])
    goal = trade_rule(view, prior)
    nearby = prior is None and best and best["target_score"] >= MIN_SEED_SCORE
    if best and (nearby or goal.scope == "refine"):
        return Decision(
            method="refine",
            candidate_id=best["id"],
            goal=goal.model_copy(update={"scope": "refine"}),
        )
    return Decision(method="global", goal=goal.model_copy(update={"scope": "global"}))


def baseline(messages, info):
    replies = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if not replies:
        part = ToolCallPart("inspect_placement", {})
    elif len(replies) == 1:
        part = ToolCallPart("rank_candidates", {})
    elif not replies[-1]["remaining"]:
        part = TextPart("Finished.")
    else:
        choice = rule(
            replies[0], replies[-1]["candidates"], replies[-1] if len(replies) > 2 else None
        )
        part = ToolCallPart("choose_placement", {"decision": choice.model_dump(mode="json")})
    return ModelResponse(parts=[part])


async def execute(folder, problem, portfolio, model):
    path = folder / "observation.json"
    path.write_text(json.dumps(problem.view, indent=2) + "\n", encoding="utf-8")
    records = []
    stage = "inspect_placement"
    adaptive = isinstance(portfolio, AdaptivePool)

    def remaining():
        return 0 if records and records[-1]["passed"] else LIMIT - len(records)

    def allowed(name):
        if not remaining():
            return False
        if adaptive and stage != "inspect_placement":
            if portfolio.restart:
                return name == "restart_search"
            return name == "choose_placement" or (
                name == "retrieve_candidate" and portfolio.can_retrieve()
            )
        return name == stage

    async def process(ctx, call_tool, name, args):
        nonlocal stage
        if not allowed(name):
            return {"stop": True}
        data = await call_tool(name, args)
        if name == "inspect_placement":
            if adaptive:
                stage = "choose_placement"
                return dict(**data, memory=portfolio.state(), remaining=remaining())
            stage = "rank_candidates"
            return data
        if name == "retrieve_candidate":
            portfolio.retrieve()
            return portfolio.feedback()
        if name == "rank_candidates":
            stage = "choose_placement"
            return dict(candidates=portfolio.ranked(), remaining=remaining())
        choice = Decision.model_validate(data)
        requested = (
            {"method": "global", "goal": args["goal"]}
            if name == "restart_search"
            else args["decision"]
        )
        if choice != Decision.model_validate(requested):
            raise ValueError("MCP worker changed portfolio decision")
        if adaptive:
            try:
                portfolio.check(choice)
            except ValueError as exc:
                raise ModelRetry(str(exc)) from exc
        record = portfolio.submit(problem, folder / f"{len(records) + 1:02}", choice, records)
        records.append(record)
        reply = joint_feedback(problem.view, record, remaining())
        reply.pop("plan")
        if adaptive:
            return reply | portfolio.feedback()
        return dict(**reply, candidates=portfolio.ranked())

    instructions = ADAPTIVE_INSTRUCTIONS if adaptive else INSTRUCTIONS
    if problem.task.board != "stm32":
        instructions = instructions.replace("switch-to-feedback", "between-group").replace(
            "history from the opposite preference",
            "a source-board search recipe from the opposite preference rerun on this board",
        )
    return await run_planner(
        folder,
        records,
        model,
        FunctionModel(baseline, model_name="portfolio-rule"),
        instructions,
        problem.task.prompt,
        ["copperloop.placement.server", str(path.resolve())],
        allowed,
        process,
        token_limit=30000,
    )
