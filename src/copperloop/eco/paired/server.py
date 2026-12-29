"""The MCP worker sees one public observation and no reference solution."""

import json
import sys
from pathlib import Path
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .orders import Proposal, Sites


def build(path):
    server = FastMCP("CopperLoop paired ECO", log_level="ERROR")

    @server.tool()
    def inspect_pair() -> dict:
        """Read the order, courtyards, net endpoints, locked lengths and fixture rectangles."""
        return json.loads(path.read_bytes())

    @server.tool()
    def probe_sites(sites: Annotated[list[Sites], Field(min_length=1, max_length=6)]) -> dict:
        """Check up to six proposed pairs of grid offsets for placement conflicts only."""
        return dict(sites=[s.model_dump() for s in sites])

    @server.tool()
    def submit_pair(proposal: Proposal) -> dict:
        """Try two grid offsets and one four-net routing permutation on a fresh board."""
        return proposal.model_dump()

    return server


if __name__ == "__main__":
    build(Path(sys.argv[1])).run(transport="stdio")
