"""Choose a first submission from public observations when the probe is exhausted."""

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from . import team
from .search import options, pairs, placement_memory, suggestion


def rank(order, a, b):
    """Prefer balanced lengths with room for an unobserved detour."""
    worst = max(a.length, b.length)
    diff = abs(a.length - b.length)
    over = max(0, worst - order["length"]) + max(0, diff - order["skew"])
    reserve = max(0, worst - order["length"] + order["skew"] / 2)
    loss = 5 * over + diff + reserve + 0.1 * worst
    return (
        round(loss, 6),
        -round(a.exposed + b.exposed, 5),
        sum(v * v for v in a.offset + b.offset),
    )


def choose(view, result, arm):
    first = team.pick_first(result)
    if first or arm == "solver":
        return dict(reason="clear" if first else "stop", proposal=first)
    if arm not in ("blind", "rescue"):
        raise ValueError("Unknown recovery policy")
    sites = [dict(a=c["a"], b=c["b"]) for c in result["search"]["choices"]]
    problems = result["placement_problems"]
    seen = {(tuple(p["a"]), tuple(p["b"])) for p in sites}
    batch = dict(sites=sites, reply=dict(placement_problems=problems))
    fixed, _ = placement_memory(view, batch, [])
    excluded = fixed if arm == "rescue" else set()
    pools = [[opt for opt in options(view, i) if (i, opt.offset) not in excluded] for i in range(2)]
    best = None
    count = 0
    for a, b in pairs(view, pools):
        if (a.offset, b.offset) in seen:
            continue
        count += 1
        score = rank(view["order"], a, b)
        if best is None or score < best[0]:
            best = score, a, b
    proposal = None
    if best:
        c = suggestion(*best[1:])
        proposal = dict(a=c["a"], b=c["b"], order=c["longest_first"])
    return dict(
        reason="extrapolate" if best else "exhausted",
        proposal=proposal,
        reranked=count,
        excluded=[
            dict(ref=view["order"]["start"][i][0], offset=list(pos)) for i, pos in sorted(excluded)
        ],
    )


def control(goal, arm):
    """Delegate the probe and every subsequent correction to the frozen solver."""
    base = team.control(goal)

    def step(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies or replies[-1].tool_name != "search_pair":
            return base.function(messages, info)
        inspect, search = replies
        p = choose(inspect.content, search.content, arm)["proposal"]
        return ModelResponse(
            parts=[ToolCallPart("submit_pair", dict(proposal=p)) if p else TextPart("Done.")]
        )

    return FunctionModel(step, model_name="geometry-recovery")
