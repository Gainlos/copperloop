"""Read-only observation and typed poses. Only the host can write the board."""

import json
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .dataset import Goal, JointGoal, Plan, Pose, TradeGoal
from .memory import Decision


def build(path):
    server = FastMCP("CopperLoop placement", log_level="ERROR")

    @server.tool()
    def inspect_placement() -> dict:
        """Get window, footprints at zero degrees, fixed obstacles, pins and limits in mm."""
        return json.loads(path.read_bytes())

    @server.tool()
    def place_components(placements: list[Pose]) -> dict:
        """Set absolute x, y and angle for each movable reference once in a new copy."""
        return Plan(placements=placements).model_dump(mode="json")

    @server.tool()
    def solve_placement(goal: Goal) -> dict:
        """Configure placement search. The host solves, runs KiCad and returns measurements."""
        return goal.model_dump(mode="json")

    @server.tool()
    def solve_group(goal: JointGoal) -> dict:
        """Set a search objective and optionally prioritize movable references with first."""
        goal.check(json.loads(path.read_bytes())["moving"])
        return goal.model_dump(mode="json")

    @server.tool()
    def solve_tradeoff(goal: TradeGoal) -> dict:
        """Search with independent compactness, group separation and pad spacing penalties."""
        goal.check(json.loads(path.read_bytes())["moving"])
        return goal.model_dump(mode="json")

    @server.tool()
    def rank_candidates() -> dict:
        """Read the host's feasible candidates, ranked for the current objective."""
        return {}

    @server.tool()
    def choose_placement(decision: Decision) -> dict:
        """Reuse by ID, refine by ID and goal, or run a fresh global search with a goal."""
        if decision.goal:
            decision.goal.check(json.loads(path.read_bytes())["moving"])
        return decision.model_dump(mode="json")

    return server


if __name__ == "__main__":
    build(Path(sys.argv[1])).run(transport="stdio")
