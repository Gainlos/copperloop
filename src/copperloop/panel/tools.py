"""Local stdio endpoint. bind the destination and public brief on the host."""

from mcp.server.fastmcp.exceptions import ToolError

from ..lineage.gateway import Public
from ..revision import core
from ..transferlab.contract import need
from . import session


class Desk(Public):
    def __init__(self, groups, out):
        self.work = session.Workshop(groups)
        self.out = out
        super().__init__(session.SCHEMAS, self.execute)
        self.attempts = 0

    def execute(self, name, args):
        result = self.work.ask(name, args)
        if name == "submit":
            # If the disk write fails this process cannot reassign its sole submission.
            core._write_snapshot(self.out, self.work.submitted())
        return result

    async def call_tool(self, name, arguments):
        self.attempts += 1
        try:
            need(self.attempts <= 32, "call_budget")
            return await super().call_tool(name, arguments)
        except Exception:
            raise ToolError("invalid_tool_request") from None
