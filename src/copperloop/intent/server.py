"""Intent tools exchange only observations and decisions. The host performs edits."""

import json
import sys
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP

from .dataset import Plan


def build(path):
    server = FastMCP("CopperLoop intent", log_level="ERROR")

    @server.tool()
    def inspect_design() -> dict:
        """Read current pins, widths, partial routing and measured USB geometry in mm."""
        return json.loads(path.read_bytes())

    @server.tool()
    def submit_plan(
        action: Literal["route", "pair", "tune", "accept", "review"],
        order: list[str] | None = None,
        grid_mm: float = 0.2,
        measured_mm: float | None = None,
        limit_mm: float | None = None,
    ) -> dict:
        """Submit a plan to the host. route needs order. For review or accepted deviation supply measured_mm and the mandatory limit_mm."""
        return Plan(
            action=action,
            order=order or [],
            grid_mm=grid_mm,
            measured_mm=measured_mm,
            limit_mm=limit_mm,
        ).model_dump(mode="json")

    return server


if __name__ == "__main__":
    build(Path(sys.argv[1])).run(transport="stdio")
