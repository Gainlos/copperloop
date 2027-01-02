"""Exercise actual stdio negotiation and the sealed, host-owned copy."""

import asyncio
import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from copperloop.bench import live, operator
from copperloop.multiplex import planner


async def interact(out):
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "from copperloop.cli import main; raise SystemExit(main())",
            "monitor",
            "serve",
            "T06",
            "--out",
            str(out),
        ],
        env={
            k: os.environ[k]
            for k in ("PATH", "PYTHONPATH", "HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME")
            if k in os.environ
        },
    )
    async with stdio_client(params) as channels, ClientSession(*channels) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert len(tools) == 4 and all(t.description for t in tools)

        async def send(tool, **args):
            r = await client.call_tool("monitor_" + tool, args)
            assert not r.isError and r.structuredContent
            return r.structuredContent

        info = await send("brief")
        old = info["head"]
        test = dict(head=old, request_id="start", scope="endpoints", assembly="B")
        issue = await send("measure", **test)
        assert issue["test"]["reading"]["failures"] == ["settle"]
        assert await send("measure", **test) == issue
        assert (await send("measure", **(test | {"assembly": "A"})))["error"] == "id_conflict"
        circuit = info["draft"]
        shape, a, b, x, c = circuit["design"]
        revision = dict(
            head=old,
            request_id="fix",
            shape=shape,
            resistors_k=[a, b, x],
            capacitor_pf=c,
            positions={"A": 8, "B": 1},
            thresholds=circuit["thresholds"],
        )
        new = await send("revise", **revision)
        assert new["ok"] and new["files"]["A"] == info["files"]["A"]
        assert new["files"]["B"] != info["files"]["B"]
        assert await send("revise", **revision) == new
        assert (await send("finish", head=old, request_id="old", action="submit"))[
            "error"
        ] == "stale_head"
        head = new["head"]
        assert not out.exists()
        final = dict(head=head, action="submit", request_id="end")
        for tag in ("B", "A"):
            sample = await send(
                "measure", head=head, request_id=tag, assembly=tag, scope="endpoints"
            )
            assert not sample["test"]["reading"]["failures"]
            if tag == "B":
                assert (await send("finish", **(final | {"request_id": "early"})))[
                    "error"
                ] == "missing_tests"
        reply = await send("finish", **final)
        assert reply["closed"] and not reply["final"]["approved"]
        assert await send("finish", **final) == reply
        return reply["receipt"]


def test_real_mcp_activity(tmp_path):
    out = tmp_path / "session"
    pin = asyncio.run(interact(out))
    h = live.read(out, pin)
    assert h.desk.design["positions"] == {"A": 8, "B": 1}
    assert len(h.accepted) == 6 and h.desk.tests == 3
    assert not h.receipt["final"]["approved"]


@pytest.mark.parametrize("number", [10**400, -(10**400), True, "0.2", float("inf"), float("nan")])
def test_request_numeric_range_precedes_float_conversion(number):
    host = live.Host("T02")
    info = host.ask("monitor_brief", {})
    rejected = host.ask(
        "monitor_revise",
        dict(
            request_id="x",
            head=info["head"],
            shape="shunt",
            resistors_k=[120, 270, 1500],
            capacitor_pf=100,
            positions={"A": 9},
            thresholds=[number, 0.47, 0.8],
        ),
    )
    assert rejected == {"ok": False, "error": "thresholds"}
    assert host.desk.calls == len(host.desk.history) == 1 and not host.desk.seen
    assert host.desk.edits == 0 and host.desk.head == info["head"]


@pytest.mark.parametrize(
    "path",
    [
        "projects/A/decoder.json",
        "projects/B/carrier.kicad_pcb",
        "projects/A/monitor-bom.csv",
        "receipt.json",
        "extra",
    ],
)
def test_edited_bytes_never_reach_native(tmp_path, monkeypatch, path):
    base = tmp_path / "project"
    h = live.Host("T04", base)
    operator.solve(h.ask, "complete", planner)
    assert live.read(base, h.pin).desk.outcome == h.desk.outcome
    with (base / path).open("ab") as f:
        f.write(b" ")
    monkeypatch.setattr(
        live.isolation, "resolve", lambda image: pytest.fail("engine on modified input")
    )
    with pytest.raises(ValueError, match="receipt_pin|changed_delivery"):
        live.verify(base, h.pin, "unused", tmp_path / "evidence.json")


def test_manual_case_has_no_native_input(tmp_path):
    base = tmp_path / "case"
    h = live.Host("T10", base)
    operator.solve(h.ask, "complete", planner)
    assert h.desk.outcome["action"] == "refer"
    assert not (base / "projects").exists()
    with pytest.raises(ValueError, match="no_submission"):
        live.verify(base, h.pin, "unused", tmp_path / "new.json")
    with pytest.raises(ValueError, match="output_exists"):
        live.Host("T01", base)
