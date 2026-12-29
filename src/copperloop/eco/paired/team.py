"""Joint planning policy and a deterministic control using the identical tool results."""

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from .search import next_hint


def instructions(original, policy):
    start, rest = original.split("You can call probe_sites", 1)
    _, end = rest.split("A small translation", 1)
    if policy == "cold":
        return original
    prompt = (
        start
        + """Call search_pair once after inspection, BEFORE any submission. Choose which channel
seems at greater risk of an unexpected detour (A or B), or neutral. The solver reserves
space in the length budget for that channel. It estimates from public geometry only and
uses the sole placement probe for its six suggestions. Do not request a second search.
Ignore choices with placement_problems. Longest_first prioritizes long editable spans.
The estimates include fixed lengths but miss hidden obstacles and competing routes.
You make every final decision. Submit explicit offsets and priority, either your own or
from a suggestion. On failure inspect the updated advice. It may suggest an unprobed
pair. For length mismatch, adjust placement, especially the shorter channel. For a
blocked net consider promoting it. Failure even when first suggests changing sites.
A small translation"""
        + end
    )
    if policy == "static":
        return prompt.replace(
            "On failure inspect the updated advice. It may suggest an unprobed\npair.",
            "On failure use the measurements to revise your proposal.",
        )
    return prompt


def advise(view, batch, attempts, replies):
    history = [(trial["proposal"], reply) for trial, reply in zip(attempts, replies, strict=True)]
    return next_hint(view, batch, history)


def pick_first(batch):
    choices = batch["search"]["choices"]
    problems = batch["placement_problems"]
    for c, issue in zip(choices, problems, strict=True):
        if not issue:
            return dict(a=c["a"], b=c["b"], order=c["longest_first"])
    return None


def control(goal, first=None):
    """Start with a fixed agent proposal or the first clear suggestion, then follow updates."""

    def step(messages, info):
        replies = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not replies:
            call = ToolCallPart("inspect_pair", {})
        elif replies[-1].tool_name == "inspect_pair":
            call = ToolCallPart("search_pair", {"goal": goal})
        else:
            last = replies[-1]
            if last.tool_name == "search_pair":
                proposal = first or pick_first(last.content)
            else:
                proposal = (last.content.get("advice") or {}).get("proposal")
            call = (
                ToolCallPart("submit_pair", dict(proposal=proposal))
                if proposal
                else TextPart("Done.")
            )
        return ModelResponse(parts=[call])

    return FunctionModel(step, model_name="geometry-only")
