"""Exercise stdio on POSIX. The fixture can kill only its own test child."""

import json
import os
import selectors
import subprocess
import sys
import time
from contextlib import contextmanager

from ..blind.workorder import parse
from ..studio import tools
from ..studio.tools import need
from . import journal, transport


def serve(root, session):
    transport.build(lambda request: journal.dispatch(root, session, request)).run(transport="stdio")


# The injection entrypoint is local to the exercise. No MCP tool selects a crash point.
CHILD = """
import os, sys
from contextlib import contextmanager
from pathlib import Path
from copperloop.continuity import journal, transport
root=Path(sys.argv[1])
session,target,moment=sys.argv[2:]
original=journal.transaction
@contextmanager
def uncommitted(*args,**kwargs):
    with original(*args,**kwargs) as db:
        yield db
        if db.total_changes==1:
            os._exit(72)
        raise RuntimeError("no insert")
def deliver(r):
    if r["op_id"]==target:
        if moment=="before":
            os._exit(71)
        if moment=="pending":
            journal.transaction=uncommitted
    reply=journal.dispatch(root,session,r)
    if r["op_id"]==target and moment=="after":
        os._exit(73)
    return reply
transport.build(deliver).run(transport="stdio")
"""
CODES = {"before": 71, "pending": 72, "after": 73}


class Closed(Exception):
    pass


class Peer:
    def __init__(self, child):
        self.child = child
        self.number = 0
        self.buffer = bytearray()

    def response(self):
        deadline = time.monotonic() + 30
        with selectors.DefaultSelector() as ready:
            ready.register(self.child.stdout, selectors.EVENT_READ)
            while b"\n" not in self.buffer:
                if not ready.select(max(0, deadline - time.monotonic())):
                    raise TimeoutError("peer_timeout")
                piece = os.read(self.child.stdout.fileno(), 65536)
                if not piece:
                    need(not self.buffer, "partial_message")
                    raise Closed(self.child.wait(timeout=5))
                self.buffer.extend(piece)
                need(len(self.buffer) <= 1_048_576, "peer_frame")
        index = self.buffer.index(10)
        data = parse(bytes(self.buffer[:index]))
        del self.buffer[: index + 1]
        need(
            data.get("jsonrpc") == "2.0" and data.get("id") == self.number and "error" not in data,
            "unexpected_reply",
        )
        return data["result"]

    def exchange(self, method, params=None, *, notification=False):
        msg = dict(jsonrpc="2.0", method=method)
        if params is not None:
            msg["params"] = params
        if not notification:
            self.number += 1
            msg["id"] = self.number
        raw = json.dumps(msg, separators=(",", ":"), allow_nan=False).encode() + b"\n"
        need(len(raw) <= 128000, "request_frame")
        self.child.stdin.write(raw)
        self.child.stdin.flush()
        if not notification:
            return self.response()

    def initialize(self):
        init = self.exchange(
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                capabilities={},
                clientInfo=dict(name="CopperLoop", version="1"),
            ),
        )
        need(init["protocolVersion"] == "2025-06-18", "mcp_version")
        self.exchange("notifications/initialized", notification=True)
        names = [v["name"] for v in self.exchange("tools/list", {})["tools"]]
        need(sorted(names) == sorted(tools.ACTIONS), "exposed_authority")

    def call(self, request):
        args = dict(request["args"], **{k: request[k] for k in ("session", "previous", "op_id")})
        result = self.exchange("tools/call", dict(name=request["tool"], arguments=args))
        if result.get("isError"):
            return dict(rejected=result["content"][0]["text"])
        return result["structuredContent"]


@contextmanager
def connect(root, session, target="", moment=""):
    need((not target and not moment) or (target and moment in CODES), "crash_configuration")
    args = (
        [sys.executable, "-c", CHILD, str(root.resolve()), session, target, moment]
        if target
        else [
            sys.executable,
            "-c",
            "from pathlib import Path;import sys;from copperloop.continuity.process import serve;serve(Path(sys.argv[1]),sys.argv[2])",
            str(root.resolve()),
            session,
        ]
    )
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={k: os.environ[k] for k in ("PATH", "LANG", "TMPDIR") if k in os.environ},
    ) as child:
        try:
            peer = Peer(child)
            peer.initialize()
            yield peer
        finally:
            if child.poll() is None:
                child.stdin.close()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
