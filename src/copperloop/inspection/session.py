"""A single budgeted MCP session. Only the host can select or read private files."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from time import monotonic

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from ..functional.grade import engines, write_json
from ..receivers.artifacts import prepare
from ..receivers.grade import baseline, evaluate
from .view import MAX_ACTIONS, MAX_SUBMISSIONS, PROTOCOL, View

TEXT = {"type": "string", "minLength": 1, "maxLength": 80}
OFFSET = {"type": "integer", "minimum": 0, "maximum": 100000}


def _tool(name, description, params, required):
    return types.Tool(
        name=name,
        description=description,
        inputSchema=dict(
            type="object", properties=params, required=required, additionalProperties=False
        ),
    )


TOOLS = [
    _tool(
        "connections",
        "Find the net and terminals attached to a reference/pin pair. Returns at most 16 contacts per page.",
        {"reference": TEXT, "pin": TEXT, "offset": OFFSET},
        ["reference", "pin"],
    ),
    _tool(
        "component",
        "Read a component's value and pins with connected nets. Use next for additional pages.",
        {"reference": TEXT, "offset": OFFSET},
        ["reference"],
    ),
    _tool(
        "submit_changes",
        "Submit a complete replacement map against the original board. Every submission consumes one attempt, including invalid proposals.",
        {
            "changes": {
                "type": "object",
                "maxProperties": 16,
                "propertyNames": TEXT,
                "additionalProperties": TEXT,
            }
        },
        ["changes"],
    ),
]
VALIDATORS = {t.name: Draft202012Validator(t.inputSchema) for t in TOOLS}
URI = "copperloop://task/requirements"


def feedback(grade):
    fields = ("status", "passed", "gates", "distinct_labels", "reason")
    response = {k: grade[k] for k in fields if k in grade}
    failures = {}
    for p in grade.get("measurements", []):
        if not p["passed"] and (
            p["signal"] not in failures or failures[p["signal"]]["margin"] > p["margin"]
        ):
            failures[p["signal"]] = p
    response["worst_failures"] = list(failures.values())
    return response


def work_order(public):
    return dict(
        **public,
        tool_budget=MAX_ACTIONS,
        submission_budget=MAX_SUBMISSIONS,
        instructions="Inspect the current terminal connections. Use series_R for resistors between the driven net and receiver, shunt_R and shunt_C between receiver and ground. Use the displayed references and exact stock labels. Each proposal replaces the previous proposal and starts from the original board. Only submit_changes can deliver a design.",
    )


class Session:
    def __init__(self, view, out, verify, *, policy="external"):
        self.view = view
        self.out = out
        self.verify = verify
        self.actions = 0
        self.submissions = 0
        self.state = "active"
        self.lock = asyncio.Lock()
        self.policy = policy
        self.start = monotonic()
        out.mkdir(parents=True, exist_ok=False)
        self.order = work_order(view.public)
        write_json(out / "order.json", self.order)

    def _write_attempt(self, changes, folder):
        try:
            actual = self.view.decode(changes)
        except ValueError:
            return dict(
                passed=False, status="invalid_artifact", reason="invalid_reference_or_label"
            )
        folder.mkdir()
        write_json(folder / "changes.json", actual)
        return self.verify(folder / "changes.json", folder / "evidence")

    async def act(self, name, arguments):
        async with self.lock:
            if self.state != "active":
                return {"error": "session_closed", "state": self.state}
            self.actions += 1
            start = monotonic()
            evidence = None
            if name == "submit_changes":
                self.submissions += 1
            try:
                if name not in VALIDATORS or not VALIDATORS[name].is_valid(arguments):
                    # A malformed request still spends its call, but cannot inject non-JSON
                    # numbers, arbitrary nested payloads or large strings into the event log.
                    arguments = None
                    reply = {"error": "invalid_tool_or_arguments"}
                    if name == "submit_changes":
                        reply.update(status="invalid_artifact", passed=False)
                elif name == "submit_changes":
                    folder = self.out / f"try-{self.submissions}"
                    report = await asyncio.to_thread(
                        self._write_attempt, arguments["changes"], folder
                    )
                    path = folder / "evidence" / "grade.json"
                    if path.is_file():
                        evidence = sha256(path.read_bytes()).hexdigest()
                    reply = feedback(report)
                    if reply["status"] == "runtime_error":
                        self.state = (
                            "timeout" if "timeout" in reply.get("reason", "") else "runtime_error"
                        )
                    elif reply["passed"]:
                        self.state = "passed"
                elif name == "connections":
                    reply = self.view.connections(**arguments)
                else:
                    reply = self.view.component(**arguments)
            except (RuntimeError, ValueError, TypeError, KeyError, IndexError, OSError) as exc:
                self.state = "runtime_error"
                reply = {"error": type(exc).__name__}
            if self.state == "active" and (
                self.actions >= MAX_ACTIONS or self.submissions >= MAX_SUBMISSIONS
            ):
                self.state = "budget_exhausted"
            response = dict(
                **reply,
                actions_left=MAX_ACTIONS - self.actions,
                submissions_left=MAX_SUBMISSIONS - self.submissions,
                state=self.state,
            )
            event = dict(
                number=self.actions,
                tool=name if name in VALIDATORS else "unknown",
                args=arguments,
                reply=response,
                grade_sha256=evidence,
                elapsed_s=round(monotonic() - start, 6),
            )
            with (self.out / "events.jsonl").open("a", encoding="utf8") as stream:
                print(json.dumps(event, allow_nan=False), file=stream)
            return response

    def finish(self):
        if self.state == "active":
            self.state = "stopped_early"
        events = self.out / "events.jsonl"
        if not events.exists():
            events.touch()
        summary = dict(
            protocol=PROTOCOL,
            case=self.order["case"],
            view=self.view.mode,
            policy=self.policy,
            status=self.state,
            actions=self.actions,
            submissions=self.submissions,
            elapsed_s=round(monotonic() - self.start, 6),
            events_sha256=sha256(events.read_bytes()).hexdigest(),
            order_sha256=sha256((self.out / "order.json").read_bytes()).hexdigest(),
        )
        write_json(self.out / "session.json", summary)
        return summary


def server(session):
    api = Server(
        "CopperLoop receiver inspection",
        instructions=(
            f"Read the work order at {URI}. Up to {MAX_ACTIONS} tool calls including "
            f"{MAX_SUBMISSIONS} complete submissions. A fresh verifier checks the saved schematic and board."
        ),
    )

    @api.list_resources()
    async def resources():
        return [types.Resource(uri=URI, name="Receiver work order", mimeType="application/json")]

    @api.read_resource()
    async def read(uri):
        if str(uri) != URI:
            raise ValueError("Unknown resource")
        return json.dumps(session.order, allow_nan=False)

    @api.list_tools()
    async def tools():
        return TOOLS

    @api.call_tool(validate_input=False)
    async def call(name, arguments):
        result = await session.act(name, arguments)
        return [types.TextContent(type="text", text=json.dumps(result, allow_nan=False))]

    return api


def verifier(bench, root, versions, control):
    def verify(source, out):
        return evaluate(bench, root, source, out, versions=versions, original=control)

    return verify


def inspect(bench, root: Path, mode):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as tmp:
        board = prepare(bench, root, Path(tmp) / "input")
        return View.from_board(board, bench, mode)


async def serve(bench, root, mode, out):
    if out.resolve().is_relative_to((root / bench.family).resolve()):
        raise ValueError("Choose a session directory outside the original project")
    verify = verifier(bench, root, engines(), baseline(bench, root))
    session = Session(inspect(bench, root, mode), out, verify)
    api = server(session)
    try:
        async with stdio_server() as (reader, writer):
            await api.run(reader, writer, api.create_initialization_options())
    finally:
        session.finish()
