"""Synthetic callbacks only. Includes one offline SDK client and stdio server."""

import asyncio
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from copperloop.orders import transport

CURSOR = "0123456789abcdef" * 2
META = {"request": "a_.-9", "cursor": CURSOR}
HIDDEN = "/secret/path-or-order"
TOOLS = {
    "resume": {},
    "brief": {},
    "scope": META,
    "station": META,
    "permit": META,
    "select_parts": META | {"target": "common"},
    "submit": META | {"action": "review"},
}


def test_descriptions_and_schemas_are_public_and_independent():
    server = transport.build(lambda *_: {})
    assert isinstance(server, FastMCP)
    items = asyncio.run(server.list_tools())
    assert [item.name for item in items] == list(TOOLS)
    for item in items:
        schema = item.inputSchema
        assert schema["type"] == "object" and schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"]) == set(TOOLS[item.name])
        assert all(spec["type"] == "string" for spec in schema["properties"].values())
        assert item.description and HIDDEN not in item.description
        assert item.outputSchema == {"type": "object"}
    items[-1].inputSchema["properties"]["action"]["enum"].append("approve")
    with pytest.raises(ValueError, match="^protocol_error$"):
        transport.validate("submit", META | {"action": "approve"})
    assert (
        "approve"
        not in asyncio.run(server.list_tools())[-1].inputSchema["properties"]["action"]["enum"]
    )


@pytest.mark.parametrize(
    "name,args",
    [
        *TOOLS.items(),
        *(("submit", META | {"action": a}) for a in ("eco", "left", "split")),
        *(("select_parts", META | {"target": t}) for t in ("eco", "left")),
        ("scope", {"request": "Z" * 48, "cursor": "f" * 32}),
        ("station", {"request": "0", "cursor": "0" * 32}),
    ],
)
def test_valid_calls_dispatch_exactly_once_without_coercion(name, args):
    calls = []

    def dispatch(n, a):
        calls.append((n, a))
        return {"ok": False, "reason": "business_rejection", "data": [0, None, 0.5, {}]}

    expected = transport.validate(name, args)
    assert expected is not args and expected == args
    result = asyncio.run(transport.build(dispatch).call_tool(name, args))
    assert calls == [(name, args)] and calls[0][1] is not args
    assert result == {"ok": False, "reason": "business_rejection", "data": [0, None, 0.5, {}]}


@pytest.mark.parametrize(
    "name,args",
    [
        ("submit", None),
        ("brief", []),
        ("resume", "{}"),
        (None, {}),
        ([], {}),
        ("unknown", {}),
        ("approve", {}),
        ("export", {}),
        ("withdraw", {}),
        ("revoke", {}),
        ("scope ", META),
        (HIDDEN, {}),
        ("q" * 100000, {}),
        ("resume", META),
        ("brief", {"path": HIDDEN}),
        ("station", {}),
        ("scope", {"request": "ok"}),
        ("permit", {"cursor": CURSOR}),
        ("permit", META | {"permission": "allow"}),
        ("scope", {None: 1, "request": "a"}),
        ("submit", META),
        ("select_parts", META),
        ("submit", META | {"action": "common"}),
        ("submit", TOOLS["submit"] | {"file": HIDDEN}),
        ("select_parts", META | {"target": "split"}),
        ("select_parts", TOOLS["select_parts"] | {"strategy": "adaptive"}),
        *(
            ("scope", META | {"request": r})
            for r in (
                "",
                ".a",
                "_b",
                "-c",
                "A" * 49,
                "a\n",
                "a\x00",
                "a b",
                "１２",
                "a/b",
                "a:1",
                "汉",
                "a" * 100000,
                True,
                7,
                1.0,
                None,
                [],
                {},
                b"abc",
            )
        ),
        *(
            ("station", META | {"cursor": c})
            for c in (
                "",
                CURSOR.upper(),
                CURSOR + "f",
                CURSOR[:-1],
                "x" * 32,
                CURSOR + "\n",
                True,
                0,
                [],
                {},
            )
        ),
        *(
            ("select_parts", META | {"target": t})
            for t in (None, True, {}, [], '"left"', "LEFT", "left ")
        ),
        *(("submit", META | {"action": a}) for a in (None, 0, True, [], {}, '"split"', "APPROVE")),
    ],
    ids=lambda v: "input" if isinstance(v, str) and len(v) > 100 else None,
)
def test_invalid_requests_never_dispatch_or_echo(name, args):
    calls = []
    server = transport.build(lambda *a: calls.append(a))
    with pytest.raises(ValueError, match="^protocol_error$"):
        transport.validate(name, args)
    with pytest.raises(ToolError, match="^protocol_error$"):
        asyncio.run(server.call_tool(name, args))
    assert calls == []


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        HIDDEN,
        {1: "key"},
        {"a": (1, 2)},
        {"a": [float("inf")]},
        {"b": float("nan")},
        {"obj": object()},
        {"text": "\ud800"},
    ],
)
def test_non_json_reply_is_a_fixed_error_without_retry(bad):
    calls = []

    def dispatch(*args):
        calls.append(args)
        return bad

    with pytest.raises(ToolError, match="^protocol_error$"):
        asyncio.run(transport.build(dispatch).call_tool("brief", {}))
    assert calls == [("brief", {})]


def test_build_rejects_non_callable():
    with pytest.raises(TypeError, match="^protocol_error$"):
        transport.build(None)


_CHILD = """
from transport import build
calls = []
def callback(name, args):
    calls.append(name)
    if name == 'submit':
        raise RuntimeError('/secret/path-or-order')
    return {'ok':True, 'args':args, 'calls':list(calls)}
build(callback).run(transport='stdio')
"""


def test_stdio_round_trip_structured_content_and_uniform_errors(capfd):
    async def exercise():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-c", _CHILD],
            cwd=str(Path(transport.__file__).parent),
        )
        async with (
            stdio_client(server) as (reader, writer),
            ClientSession(reader, writer) as client,
        ):
            await client.initialize()
            assert [t.name for t in (await client.list_tools()).tools] == list(TOOLS)
            for name, args in (("brief", {}), ("select_parts", TOOLS["select_parts"])):
                result = await client.call_tool(name, args)
                assert not result.isError and result.structuredContent["args"] == args
            for name, args in (
                ("scope", META | {"cursor": True}),
                ("permit", META | {"path": HIDDEN}),
                ("submit", META | {"action": HIDDEN}),
                ("submit", TOOLS["submit"]),
                ("approve", {"approval": HIDDEN}),
                (HIDDEN, {}),
            ):
                err = await client.call_tool(name, args)
                assert err.isError and err.structuredContent is None
                assert [part.text for part in err.content] == ["protocol_error"]
            status = await client.call_tool("resume", {})
            assert status.structuredContent == {
                "ok": True,
                "args": {},
                "calls": ["brief", "select_parts", "submit", "resume"],
            }

    asyncio.run(asyncio.wait_for(exercise(), timeout=20))
    output = capfd.readouterr()
    assert HIDDEN not in output.out + output.err
