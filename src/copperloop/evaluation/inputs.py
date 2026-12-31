"""Input conditions for the paired study. Policies see the brief and delivered maps only."""

import json

from mcp.server.fastmcp import FastMCP

from . import grid_search, open_map, region, spatial
from .session import INSTRUCTION, compact, parse_action

BAD = {"error": "Unsupported action or bounds. Follow the input and waypoint contract."}


def direct(mode):
    return mode in ("legacy", "open")


def initial(view, mode):
    if not direct(mode):
        return None
    return dict(window=view["brief"]["window"], **spatial.inspect(view, "both"))


def message(view, mode, hybrid):
    preamble, _, rest = INSTRUCTION.partition("Actions: ")
    prompt = preamble.replace("Maps simplified", "Reference map simplified")
    prompt += 'Actions: {"tool":"submit"' + rest.split('{"tool":"submit"')[1]
    prompt = prompt.replace(" No other actions.", "")
    if mode == "mcp":
        prompt += ' Also allowed: {"tool":"inspect_window","area":"both"} for full maps.'
    if mode == "region":
        prompt += (
            ' Also allowed: {"tool":"inspect_region","bounds":[left,top,right,bottom]}'
            " for both maps in a subwindow. Use numeric mm coordinates, at least 0.05 mm"
            " per axis, inside the original window. Geometry beyond the requested area"
            " is unknown. Request the whole window if needed."
        )
    if hybrid:
        prompt += (
            ' Also allowed: {"tool":"propose_route"} gives an ungraded grid suggestion'
            " using only the latest map if it includes both ends. Decide what to submit."
        )
    return prompt + "\n" + compact({**view["brief"], **(initial(view, mode) or {})})


def parse(text):
    t = text.strip().removeprefix("```").removesuffix("```").removeprefix("json").strip()
    try:
        obj = json.loads(t)
    except (ValueError, RecursionError):
        return "invalid", {}
    if isinstance(obj, dict) and set(obj) == {"tool", "bounds"} and obj["tool"] == "inspect_region":
        b = obj["bounds"]
        if (
            isinstance(b, list)
            and len(b) == 4
            and all(type(x) in (float, int) and -1e4 <= x <= 1e4 for x in b)
        ):
            return "inspect_region", {"bounds": b}
        return "invalid", {}
    return parse_action(text)


def plan(arm, mode, brief, latest):
    """No hidden map access. An uninspected or partial region cannot yield a suggestion."""
    if latest is None:
        return None
    left, top, right, bottom = latest["window"]
    if not all(left <= x <= right and top <= y <= bottom for x, y in brief["ends"]):
        return None
    local = dict(
        brief={**brief, "grid_window": brief["window"], "window": latest["window"]},
        reference=latest["reference"],
        blocked=latest["blocked"],
    )
    if arm == "naive":
        a, b = brief["ends"]
        return [] if a[0] == b[0] or a[1] == b[1] else [[b[0], a[1]]]
    if arm == "solver":
        return (spatial if mode == "legacy" else open_map).solve(local)
    return grid_search.solve(local, legacy=mode == "legacy")


def control(arm, mode, brief, latest):
    if latest is None:
        if mode == "region":
            return "inspect_region", {"bounds": region.default_window(brief)}
        return "inspect_window", {"area": "both"}
    return "submit", {"waypoints": plan(arm, mode, brief, latest)}


class Window:
    """One instance per session. Both offline replay and the MCP worker use this contract."""

    def __init__(self, view, mode, hybrid):
        self.view, self.mode, self.hybrid = view, mode, hybrid
        self.latest = initial(view, mode)
        self.map_chars = len(compact({**view["brief"], **(self.latest or {})}))

    def allows(self, tool, args):
        return (
            (tool == "inspect_region" and self.mode == "region")
            or (tool == "inspect_window" and self.mode == "mcp" and args == {"area": "both"})
            or (tool == "propose_route" and self.hybrid)
        )

    def reply(self, tool, args):
        if not self.allows(tool, args):
            return BAD
        if tool == "propose_route":
            mids = plan("grid", self.mode, self.view["brief"], self.latest)
            if mids is None:
                return {"error": "First inspect a single window covering both endpoints."}
            return {"waypoints": mids}
        bounds = args.get("bounds", self.view["brief"]["window"])
        try:
            self.latest = region.select(self.view, bounds)
        except ValueError:
            return BAD
        self.map_chars += len(compact(self.latest))
        return self.latest

    def server(self):
        mcp = FastMCP("Input comparison", log_level="ERROR")

        if self.mode == "region":

            @mcp.tool()
            def inspect_region(bounds: list[float]) -> dict:
                """Inspect reference and blocked maps for one rectangle in mm."""
                return self.reply("inspect_region", {"bounds": bounds})

        if self.mode == "mcp":

            @mcp.tool()
            def inspect_window(area: str) -> dict:
                """Inspect both maps for the full board window."""
                return self.reply("inspect_window", {"area": area})

        if self.hybrid:

            @mcp.tool()
            def propose_route() -> dict:
                """Use only the last delivered maps to propose one route."""
                return self.reply("propose_route", {})

        return mcp
