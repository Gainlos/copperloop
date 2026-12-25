"""Stateful MCP routing worker. The host selects the input and owns every file write."""

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from ..board import read_board
from .engine import GROUPS, Router


def build(source, group):
    router = Router(read_board(source), group)
    server = FastMCP("CopperLoop competition", log_level="ERROR")
    inspected = False

    @server.tool()
    def inspect_networks() -> dict:
        """Read all pin coordinates, spans, widths, obstacles and routing limits in mm."""
        nonlocal inspected
        inspected = True
        return router.describe()

    @server.tool()
    def route_networks(order: list[str]) -> dict:
        """First list all nets in priority order. On retries include every missing net and any connected nets to rip up. Other routes stay locked."""
        if not inspected:
            raise ValueError("Inspect the signal group first")
        return router.submit(order)

    return server


if __name__ == "__main__":
    build(Path(sys.argv[1]), GROUPS[sys.argv[2]]).run(transport="stdio")
