"""Scoped MCP tools. Only the host has the original board and the grader."""

import json
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .actions import Decision
from .preflight import geometry


def build(path):
    server = FastMCP("CopperLoop ECO", log_level="ERROR")

    @server.tool()
    def inspect_eco() -> dict:
        """Read the work order, old track segments and moved pad geometry in mm."""
        return json.loads(path.read_bytes())

    @server.tool()
    def check_eco_geometry() -> dict:
        """Check moved pad contacts, straight extension directions and locks without editing."""
        return geometry(json.loads(path.read_bytes()))

    @server.tool()
    def submit_eco(decision: Decision) -> dict:
        """Submit ordered per-net edits or a review_net with no edits. Return host feedback."""
        return decision.model_dump(mode="json")

    return server


if __name__ == "__main__":
    build(Path(sys.argv[1])).run(transport="stdio")
