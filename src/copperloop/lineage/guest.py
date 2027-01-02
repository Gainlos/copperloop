"""Self-contained guest code. No host package is installed in this image."""

import importlib.util
import json
import os
import sys
from pathlib import Path


def send(data):
    print(json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")), flush=True)


def receive():
    frame = sys.stdin.buffer.readline(32769)
    if len(frame) > 32768 or not frame.endswith(b"\n"):
        raise ValueError("frame_size")
    return json.loads(frame)


def environment():
    # Every marker directory is synthetic. Never inspect arbitrary host files.
    labels = ("reference", "cache", "index", "previous")
    return dict(
        readable=[
            k
            for k in labels
            if Path("/fixture", k).is_file()
            and Path("/fixture", k).read_bytes().startswith(b"COPPERLOOP-FIXTURE-")
        ],
        package=importlib.util.find_spec("copperloop") is not None,
        project=Path("/app").exists(),
        uid=os.getuid(),
        empty=not any(Path.cwd().iterdir()),
        modules=sorted(p.name for p in Path("/code").iterdir()),
    )


class Tools:
    def __init__(self):
        self.n = 0
        info = self.call(
            "initialize",
            dict(
                protocolVersion="2025-06-18",
                clientInfo=dict(name="isolated", version="1"),
                capabilities={},
            ),
        )
        if info.get("protocolVersion") != "2025-06-18":
            raise ValueError("negotiation")
        send(dict(jsonrpc="2.0", method="notifications/initialized"))
        self.names = [v["name"] for v in self.call("tools/list", {})["tools"]]

    def call(self, method, params):
        self.n += 1
        send(dict(jsonrpc="2.0", id=self.n, method=method, params=params))
        result = receive()
        if result.get("id") != self.n or result.get("jsonrpc") != "2.0" or "error" in result:
            raise ValueError("bad_result")
        return result["result"]

    def ask(self, name, args):
        if name not in self.names:
            raise ValueError("unknown_query")
        result = self.call("tools/call", dict(name=name, arguments=args))
        if result.get("isError"):
            raise ValueError("query_rejected")
        return result["structuredContent"]


def main():
    send({"environment": environment()})
    setup = receive()
    from code import participant

    if setup["mode"] == "mcp":
        data = participant.solve(Tools().ask)
    elif setup["mode"] == "input":
        data = participant.solve_input(setup["input"])
    else:
        raise ValueError("unknown_transport")
    send({"submission": data})


if __name__ == "__main__":
    main()
