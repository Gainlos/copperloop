"""Offline baseline using the same MCP observations and scoring loop as a live planner."""

from math import floor, sqrt

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel


def propose(info, anchor, history):
    task = info["task"]
    radius = task["radius_mm"]
    limit = min(task["max_area_mm2"], 2 * radius**2)
    aim = task["min_area_mm2"] * 100 / task["min_coverage"]
    area = min(limit, max(aim * 1.13, 0.78 * limit))
    gap = max(task["min_clearance_mm"], task.get("gap_mm") or 0)
    if history:
        last = history[-1]["grade"]
        if last["connected_mm2"] < task["min_area_mm2"]:
            area = min(
                limit,
                last["window_mm2"] * task["min_area_mm2"] / max(1, last["connected_mm2"]) * 1.06,
            )
        else:
            area = max(task["min_area_mm2"], last["window_mm2"] * 0.91)
        if "via_gap" in history[-1]["failed_checks"]:
            gap += max(0, gap - (last.get("via_gap_mm") or 0)) + 0.01
    half = floor(sqrt(area) * 500) / 1000
    left, top, right, bottom = info["bounds_mm"]
    margin = info["edge_margin_mm"] + 0.01
    x, y = anchor
    # Clip against the bounding box here. The host still checks the true perimeter.
    region = [
        max(left + margin, x - half),
        max(top + margin, y - half),
        min(right - margin, x + half),
        min(bottom - margin, y + half),
    ]
    return {
        "region": [round(n, 3) for n in region],
        "clearance_mm": round(min(gap, task["max_clearance_mm"]), 3),
    }


def spatial_policy():
    def turn(messages, info):
        results = [p for msg in messages for p in msg.parts if isinstance(p, ToolReturnPart)]

        def call(tool, **args):
            return ModelResponse(parts=[ToolCallPart(tool, args)])

        def stop():
            return ModelResponse(parts=[TextPart("Spatial baseline finished.")])

        if not results:
            return call("inspect_pcb")
        board = results[0].content
        task = board["task"]
        last = results[-1]
        if last.tool_name == "inspect_pcb":
            return call("locate_component", reference=task["reference"])
        if last.tool_name == "locate_component":
            x, y = last.content["at"]
            return call("find_vias", x=x, y=y, net="GND")
        if last.tool_name == "preview_zone":
            return call("apply_zone")
        history = [r.content for r in results if r.tool_name == "apply_zone"]
        if history and not history[-1]["attempts_remaining"]:
            return stop()
        ground = results[2].content["vias"][0]["at"]
        if len(results) == 3 and task.get("protect_net"):
            return call("find_vias", x=ground[0], y=ground[1], net=task["protect_net"])
        geometry = propose(board, ground, history)
        if last.tool_name != "inspect_region":
            return call("inspect_region", **geometry)
        by_side = last.content["layers"]
        for side in sorted(by_side, key=lambda s: by_side[s]["blocked_estimate_mm2"]):
            if task["layer"] not in ("auto", side):
                continue
            plan = dict(action="local", net="GND", layer=side, **geometry)
            if not any(a["plan"] == plan for a in history):
                return call("preview_zone", **plan)
        return stop()

    return FunctionModel(turn, model_name="spatial-baseline")
