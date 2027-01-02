"""Local stdio adapter. Receipts are checked by deterministic replay, not signatures."""

from mcp.server.fastmcp.exceptions import ToolError

from ..docking.contract import pin
from ..lineage.gateway import LIMIT, Public
from ..revision import core
from ..servicebench import policy, revision
from ..transferlab.contract import need
from . import audit, judge, workshop


class Desk(Public):
    def __init__(self, base, name, out):
        self.shop = workshop.Workshop(policy.conditions(policy.SELECTED[name]))
        self.base = base
        self.order = name
        self.out = out
        self.attempts = 0
        super().__init__(workshop.SCHEMAS, self.act)

    def act(self, name, args):
        result = self.shop.ask(name, args)
        if self.shop.decision is not None:
            receipt = dict(
                protocol=audit.POLICY,
                order=self.order,
                source=core._index(self.base),
                ledger=self.shop.ledger,
            )
            if "parts" in result:
                modified = revision.replace(self.base, result["parts"])
                core._write_snapshot(self.out / "project", modified)
                receipt["files"] = core._index(modified)
            core._write_record(self.out / "receipt.json", receipt)
        return result

    async def call_tool(self, name, arguments):
        self.attempts += 1
        try:
            need(self.attempts <= LIMIT, "attempts")
            return await super().call_tool(name, arguments)
        except Exception:
            raise ToolError("request outside service policy") from None


def evaluate(base, folder, name, task):
    need(folder.is_dir() and not folder.is_symlink(), "folder")
    receipt = core._read_record(folder / "receipt.json")
    need(
        receipt["protocol"] == audit.POLICY
        and receipt["order"] == name
        and receipt["source"] == core._index(base),
        "binding",
    )
    shop = workshop.Workshop(task["settings"])
    turns = receipt["ledger"]
    need(type(turns) is list and 2 <= len(turns) <= LIMIT, "turns")
    for t in turns:
        shop.ask(t["name"], t["args"])
    need(shop.decision is not None and pin(turns) == pin(shop.ledger), "altered exchange")
    files = {p.name for p in folder.iterdir()}
    if "parts" in shop.decision:
        need(files == {"receipt.json", "project"}, "extra")
        expected = revision.replace(base, shop.decision["parts"])
        need(receipt["files"] == core._index(expected), "handoff")
        saved = core._read_snapshot(folder / "project", receipt["files"])
        judge.project(saved, base, shop.decision)
    else:
        need(files == {"receipt.json"} and "files" not in receipt, "unexpected submission")
    return dict(
        native_rerun=False,
        decision=shop.decision,
        result=judge.inspect(task, shop.decision, turns),
        previews=shop.probes,
        calls=len(turns),
    )
