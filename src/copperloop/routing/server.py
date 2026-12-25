"""Read-only MCP worker. The host owns the write budget, workspace and verifier."""

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from ..board import read_board
from .board import CASES, Route, Scene
from .search import Policy, solve


def build_server(source: Path, level: str, mode: str):
    scene = Scene(read_board(source), CASES[level])
    server = FastMCP("CopperLoop routing", log_level="ERROR")
    inspected = False

    @server.tool()
    def inspect_routing() -> dict:
        """Call first. Read all target terminals, layers, mm constraints and task keepout."""
        nonlocal inspected
        inspected = True
        return scene.describe()

    @server.tool()
    def inspect_window(layer: int, window: list[float]) -> dict:
        """Foreign copper envelopes [kind,xmin,ymin,xmax,ymax] in a window [xmin,ymin,xmax,ymax]. Shrink if truncated."""
        if len(window) != 4 or not window[0] < window[2] or not window[1] < window[3]:
            raise ValueError("Use an ordered rectangle")
        return scene.nearby(layer, tuple(window))

    if mode == "direct":

        @server.tool()
        def submit_paths(paths: list[list[list[float]]]) -> dict:
            """Grade complete polylines. Each point is [x,y,layer]. Repeat xy with changed layer for a via."""
            if not inspected:
                raise ValueError("Call inspect_routing first")
            return Route(paths=paths).model_dump(mode="json")
    elif mode == "astar":

        @server.tool()
        def route_astar(
            order: list[str], step_mm: float = 0.2, bend_cost: float = 0.25, via_cost: float = 2.0
        ) -> dict:
            """Grade A* from the first pin, joining each next pin to the tree. Name each pin once. Step 0.125–0.4 mm, bend cost 0–2, via cost 0–10."""
            if not inspected:
                raise ValueError("Call inspect_routing first")
            policy = Policy(order=order, step_mm=step_mm, bend_cost=bend_cost, via_cost=via_cost)
            try:
                return solve(scene, policy).model_dump(mode="json")
            except ValueError as exc:
                return {"rejected": str(exc)}
    else:
        raise ValueError("Unknown routing mode")
    return server


if __name__ == "__main__":
    build_server(Path(sys.argv[1]), sys.argv[2], sys.argv[3]).run(transport="stdio")
