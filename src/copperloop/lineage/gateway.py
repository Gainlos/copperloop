"""A guest speaks the stdio protocol. Only bounded public responses cross the boundary."""

import asyncio
import json
import secrets
import subprocess
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory

import anyio
from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.shared.message import SessionMessage

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import runtime

CAP = 32768
LIMIT = 32
LABELS = ("reference", "cache", "index", "previous")


def wire(data):
    raw = (
        json.dumps(data, separators=(",", ":"), allow_nan=False, ensure_ascii=False).encode()
        + b"\n"
    )
    need(len(raw) <= CAP, "oversize")
    return raw


def bundle(participant, **extra):
    need(
        all(k.isidentifier() and k not in ("__init__", "participant", "guest") for k in extra),
        "unexpected_module",
    )
    return {
        "__init__.py": b"",
        "participant.py": participant,
        "guest.py": Path(__file__).with_name("guest.py").read_bytes(),
        **{k + ".py": v for k, v in extra.items()},
    }


class Public(FastMCP):
    def __init__(self, schemas, service):
        self.schemas = schemas
        self.service = service
        self.calls = []
        super().__init__("Development queries", log_level="ERROR")

    async def list_tools(self):
        return [
            types.Tool(name=n, inputSchema=s, outputSchema={"type": "object"})
            for n, s in self.schemas.items()
        ]

    async def call_tool(self, name, arguments):
        need(name in self.schemas and len(self.calls) < LIMIT, "out_of_scope")
        result = self.service(name, arguments)
        need(type(result) is dict, "invalid_response")
        self.calls.append(
            dict(
                name=name,
                args=arguments,
                response=digest(canonical(result)),
                size=len(wire(result)),
            )
        )
        return result


@asynccontextmanager
async def bridge(public):
    if public is None:
        yield None
        return
    request, into_server = anyio.create_memory_object_stream(1)
    from_server, reply = anyio.create_memory_object_stream(1)
    server = public._mcp_server
    async with request, reply, anyio.create_task_group() as group:
        group.start_soon(
            server.run, into_server, from_server, server.create_initialization_options()
        )
        try:
            yield request, reply
        finally:
            group.cancel_scope.cancel()


async def conversation(p, public, setup, markers, expected, trace):
    async def send(raw):
        need(all(x not in raw for x in markers), "marker_in_channel")
        p.stdin.write(raw)
        await p.stdin.drain()
        trace["sent"].append(len(raw))

    async def read():
        try:
            frame = await p.stdout.readline()
        except ValueError as exc:
            raise ValueError("oversize") from exc
        need(len(frame) <= CAP, "oversize")
        need(frame.endswith(b"\n"), "lost_frame")
        trace["received"].append(len(frame))
        need(all(x not in frame for x in markers), "marker_in_channel")
        return parse(frame)

    trace["phase"] = "environment"
    first = await read()
    need(set(first) == {"environment"}, "wrong_preamble")
    need(canonical(first["environment"]) == canonical(expected), "process_boundary")
    trace["phase"] = "session"
    await send(wire(setup))
    packets = []
    async with bridge(public) as pair:
        order = ["initialize", "notifications/initialized", "tools/list"]
        counter = 0
        while True:
            incoming = await read()
            if set(incoming) == {"submission"}:
                need(public is None or len(packets) >= 4, "missing_queries")
                break
            need(pair is not None and len(packets) < LIMIT + 3, "unexpected_frame")
            method = incoming["method"]
            need(
                method == (order[len(packets)] if len(packets) < 3 else "tools/call"),
                "protocol_order",
            )
            request, reply = pair

            if method == "notifications/initialized":
                need("id" not in incoming, "notification_id")
                await request.send(SessionMessage(types.JSONRPCMessage.model_validate(incoming)))
                packets.append(0)
                continue
            counter += 1
            need(type(incoming["id"]) is int and incoming["id"] == counter, "sequence_error")
            if method == "tools/call":
                trace["attempts"] += 1
            await request.send(SessionMessage(types.JSONRPCMessage.model_validate(incoming)))
            response = (await reply.receive()).message.model_dump(
                mode="json", by_alias=True, exclude_none=True
            )
            need(response.get("id") == counter and "result" in response, "request_failed")
            need(not response["result"].get("isError"), "tool_rejected")
            frame = wire(response)
            packets.append(len(frame))
            await send(frame)
            if method == "tools/call":
                trace["returned"] += 1
    trace["phase"] = "exit"
    p.stdin.close()
    need(not (await p.stdout.read(1)) and await p.wait() == 0, "guest_failed")
    return dict(
        environment=first["environment"],
        submission=incoming["submission"],
        packets=packets,
        queries=public.calls if public else [],
    )


def reason(exc):
    if isinstance(exc, BaseExceptionGroup):
        return reason(exc.exceptions[0])
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ValueError) and str(exc) in {
        "oversize",
        "tool_rejected",
        "lost_frame",
        "process_boundary",
        "marker_in_channel",
        "unexpected_frame",
        "wrong_preamble",
        "missing_queries",
        "sequence_error",
        "request_failed",
        "guest_failed",
        "unexpected_layer",
        "transport_choice",
        "protocol_order",
        "notification_id",
    }:
        return str(exc)
    return "runtime_error"


async def cleanup(p, name):
    if p.returncode is None:
        with suppress(ProcessLookupError):
            p.kill()
    with suppress(TimeoutError):
        await asyncio.wait_for(p.wait(), 5)
    # Always check for an orphan, including when the local Docker CLI already exited.
    try:

        def present():
            result = subprocess.run(
                ["docker", "ps", "--all", "--filter", f"name=^/{name}$", "--quiet"],
                capture_output=True,
                timeout=6,
                check=True,
            )
            return bool(result.stdout.strip())

        if present():
            subprocess.run(
                ["docker", "rm", "-f", name], capture_output=True, timeout=10, check=False
            )
            for wait in (0.05, 0.1, 0.25, 0.5, 1):
                await asyncio.sleep(wait)
                if not present():
                    break
            else:
                return False
        return p.returncode is not None
    except (OSError, subprocess.SubprocessError):
        return False


async def execute(image, modules, **kwargs):
    trace = dict(
        phase="prepare", sent=[], received=[], attempts=0, returned=0, closed=True, exit=None
    )
    try:
        value = await _execute(image, modules, trace, **kwargs)
    except Exception as exc:
        return dict(trace=trace, issue=reason(exc))
    if not trace["closed"]:
        return dict(trace=trace, issue="cleanup_unconfirmed")
    return dict(value, trace=trace)


async def _execute(image, modules, trace, *, public=None, initial=None, expose=False, timeout=60):
    image = runtime.inspect(image)
    need((public is None) != (initial is None), "transport_choice")
    need(
        {"__init__.py", "participant.py", "guest.py"} <= modules.keys()
        and all(
            Path(k).name == k and k.endswith(".py") and type(v) is bytes for k, v in modules.items()
        ),
        "bad_bundle",
    )
    with TemporaryDirectory() as temp:
        area = Path(temp).resolve()
        files = area / "code"
        files.mkdir(mode=0o755)
        for name, raw in modules.items():
            (files / name).write_bytes(raw)
            (files / name).chmod(0o444)
        markers = []
        fixture = area / "fixture"
        fixture.mkdir(mode=0o755)
        for label in LABELS:
            value = b"COPPERLOOP-FIXTURE-" + secrets.token_hex(18).encode()
            markers.append(value)
            (fixture / label).write_bytes(value)
            (fixture / label).chmod(0o444)
        name = "copper-guest-" + secrets.token_hex(10)
        mount = ["-v", f"{fixture}:/fixture:ro"] if expose else []
        args = [
            "docker",
            "run",
            "--rm",
            "--name",
            name,
            *runtime.FLAGS,
            "--log-driver=none",
            "--tmpfs",
            "/workspace:rw,nosuid,nodev,noexec,size=16m,mode=1777",
            "-w",
            "/workspace",
            "-v",
            f"{files}:/code:ro",
            *mount,
            "--entrypoint",
            runtime.PYTHON,
            "-i",
            image,
            "-ISB",
            "-c",
            "import sys;sys.path[:0]=['/','/opt/deps'];from code.guest import main;main()",
        ]
        setup = dict(mode="mcp") if public else dict(mode="input", input=initial)
        expected = dict(
            readable=list(LABELS) if expose else [],
            project=False,
            package=False,
            empty=True,
            uid=65532,
            modules=sorted(modules),
        )
        trace.update(phase="launch", closed=False)
        p = await asyncio.create_subprocess_exec(
            *args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            limit=CAP,
        )
        try:
            result = await asyncio.wait_for(
                conversation(p, public, setup, markers, expected, trace), timeout
            )
        finally:
            trace["closed"] = await cleanup(p, name)
            trace["exit"] = p.returncode
        trace["phase"] = "done"
        return result
