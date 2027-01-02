"""A standalone local endpoint: bind one work order, no provider credentials required."""

from mcp.server.fastmcp.exceptions import ToolError

from ..docking.contract import pin
from ..lineage.gateway import Public
from ..revision import core
from ..rewire import grade, order
from ..transferlab.contract import need
from . import audit, decision, study, workbench


class Desk(Public):
    def __init__(self, base, key, out):
        self.shop = workbench.Workshop(base, order.ORDERS[key], grade.Instrument())
        self.key = key
        self.out = out
        self.attempts = 0
        super().__init__(workbench.SCHEMAS, self.act)

    def act(self, name, args):
        result = self.shop.ask(name, args)
        if self.shop.decision is not None:
            data = dict(
                schema=1,
                policy=audit.POLICY,
                key=self.key,
                choice=result,
                original=grade.fingerprint(self.shop.initial),
            )
            if result["action"] == "deliver":
                files = self.shop.tickets[result["ticket"]]
                core._write_snapshot(self.out / "project", files)
                data["submitted"] = grade.fingerprint(files)
            core._write_record(self.out / "actions.json", dict(turns=self.shop.ledger))
            data["log"] = pin(self.shop.ledger)
            core._write_record(self.out / "receipt.json", data)
        return result

    async def call_tool(self, name, arguments):
        self.attempts += 1
        try:
            need(self.attempts <= 32, "attempts")
            return await super().call_tool(name, arguments)
        except Exception:
            raise ToolError("invalid_request") from None


def evaluate(base, folder, key):
    need(not folder.is_symlink() and folder.is_dir(), "folder")
    receipt = core._read_record(folder / "receipt.json")
    turns = core._read_record(folder / "actions.json")["turns"]
    item = order.ORDERS[key]
    initial = order.start(base, item)
    need(
        receipt["policy"] == audit.POLICY
        and receipt["key"] == key
        and receipt["original"] == grade.fingerprint(initial),
        "binding",
    )
    need(
        pin(turns) == receipt["log"] and 2 <= len(turns) <= 32 and turns[0]["name"] == "brief",
        "ledger",
    )
    choice = receipt["choice"]
    files = None
    proposals = 0
    issued = {"original": initial}
    for t in turns[1:-1]:
        need(t["name"] in ("measure", "copper", "propose"), "closed")
        if t["name"] == "propose":
            proposals += 1
            need(proposals <= order.LIMIT, "proposals")
            if t["reply"]["status"] == "measured":
                from ..rewire import permit

                f = permit.build(initial, item, **t["args"])
                ticket = pin(dict(position=proposals, data=grade.fingerprint(f)))
                need(ticket == t["reply"]["ticket"], "issued")
                issued[ticket] = f
    if choice["action"] == "deliver":
        ticket = choice["ticket"]
        expected = dict(
            name="deliver", args=dict(ticket=ticket), reply=dict(action="deliver", ticket=ticket)
        )
        need(ticket in issued, "unissued")
        files = study.read(folder / "project", receipt["submitted"])
        need(files == issued[ticket], "content")
    else:
        need(not (folder / "project").exists() and "submitted" not in receipt, "extra")
        expected = dict(
            name="escalate",
            args=choice["evidence"],
            reply=dict(action="review", evidence=choice["evidence"]),
        )
    need(pin(expected) == pin(turns[-1]) and pin(choice) == pin(expected["reply"]), "terminal")
    lab = grade.Instrument()
    inspection = decision.inspect(lab, base, key, choice, files)
    return dict(inspection=inspection, raw=lab.snapshot())
