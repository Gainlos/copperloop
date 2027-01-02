"""An application-facing stdio service. No grading, credentials or file arguments on MCP."""

from copy import deepcopy

from mcp import types
from mcp.server.fastmcp import FastMCP

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..multiplex import study, validation
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import schemas, session


def numeric(args):
    """Guard the public endpoint before the frozen study's float conversion."""
    if type(args) is not dict:
        return False
    cuts = args.get("thresholds")
    return (
        type(cuts) is list
        and len(cuts) == 3
        and all(type(v) in (int, float) and 0 < v < 1 for v in cuts)
    )


def versions(desk):
    if desk.outcome["action"] == "refer":
        return {}
    return session.validate(desk.order, desk.design)


def package(desk, receipt):
    raw = {"receipt.json": canonical(receipt)}
    for slot, (_, files) in versions(desk).items():
        raw.update({"projects/" + slot + "/" + k: v for k, v in files.items()})
    return raw


class Host:
    """Seal only successful operations. Invalid input and private tool text stay out."""

    def __init__(self, case, out=None):
        self.case = case
        self.out = out
        self.desk = session.Desk(case)
        self.accepted = []
        self.receipt = None
        self.pin = None
        if out is not None:
            core._fresh(out, ())

    def ask(self, name, args):
        if name == "monitor_revise" and not numeric(args):
            return dict(ok=False, error="thresholds")
        before = len(self.desk.history)
        response = self.desk.call(name, args)
        if response.get("ok") and len(self.desk.history) > before:
            self.accepted.append(dict(tool=name, args=deepcopy(args)))
        if name == "monitor_finish" and response.get("ok"):
            if self.receipt is None:
                receipt = dict(
                    schema="monitor-session-1",
                    case=self.case,
                    accepted=self.accepted,
                    final=self.desk.outcome,
                    checked=self.desk.checked,
                )
                if self.out is not None:
                    core._write_snapshot(self.out, package(self.desk, receipt))
                self.receipt = receipt
                self.pin = digest(canonical(receipt))
            response["receipt"] = self.pin
        return response


class Endpoint(FastMCP):
    def __init__(self, host):
        self.host = host
        super().__init__(
            "CopperLoop Monitor",
            log_level="ERROR",
            instructions="Start with monitor_brief. Keep the receipt from monitor_finish outside the project. "
            "Both boards share a BOM and thresholds. This service only proposes a review copy.",
        )

    async def list_tools(self):
        return [
            types.Tool(
                name=k, description=s["description"], inputSchema=s, outputSchema={"type": "object"}
            )
            for k, s in schemas.SCHEMAS.items()
        ]

    async def call_tool(self, name, arguments):
        return self.host.ask(name, arguments)


def read(folder, pin):
    raw = review.files(folder, limit=2 * 1024 * 1024)
    need("receipt.json" in raw and digest(raw["receipt.json"]) == pin, "receipt_pin")
    record = core._read_record(folder / "receipt.json")
    host = Host(record["case"])
    calls = record["accepted"]
    need(type(calls) is list and 0 < len(calls) <= session.MAX_CALLS, "record_size")
    for call in calls:
        answer = host.ask(call["tool"], call["args"])
        need(answer["ok"], "rejected_record")
    need(
        host.pin == pin and host.receipt is not None and raw == package(host.desk, host.receipt),
        "changed_delivery",
    )
    return host


def verify(folder, pin, image, out):
    core._fresh(out, (folder,))
    host = read(folder, pin)
    designs = versions(host.desk)
    need(designs, "no_submission")
    engine = isolation.resolve(image)
    rows = {}
    for tag, (job, raw) in designs.items():
        # Evaluate the regenerated set after matching every byte, never arbitrary input.
        r = study.evaluate(job, raw, engine)
        validation.inspect_grade(job, raw, r)
        rows[tag] = r
    read(folder, pin)
    state = {k: r["status"] for k, r in rows.items()}
    result = dict(
        receipt=pin,
        fresh_native=len(rows),
        image=engine,
        statuses=state,
        complete=all(s == "pass" for s in state.values()),
        approved=False,
    )
    core._write_record(out, dict(summary=result, records=rows))
    return result
