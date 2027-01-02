"""MCP protocol tests use only an in-memory transport and synchronous dummy sessions."""

import asyncio
import json

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from copperloop.studio.mcp import build


def _reply(**overrides):
    return dict(ok=True, revision=2, state="draft", remaining=16, result={}) | overrides


def test_discovery_and_all_eight_tools_forward_exactly_one_call():
    calls = []
    default = {"steps": [{"start": 0, "on": True, "samples": [0.5, 1, None]}]}

    def dispatch(name, args):
        calls.append((name, args))
        return _reply(result={"default_plan": default} if name == "brief" else {"accepted": name})

    async def exercise():
        server = build(dispatch)
        assert isinstance(server, FastMCP)
        async with create_connected_server_and_client_session(server) as client:
            registry = (await client.list_tools()).tools
            signatures = {
                "brief": [],
                "anchors": [],
                "window": ["x", "y", "radius", "offset", "limit"],
                "draft": [],
                "propose": ["design", "revision"],
                "edit": ["revision", "values"],
                "self_test": ["revision", "plan"],
                "submit": ["revision"],
            }
            assert [tool.name for tool in registry] == list(signatures)
            assert (await client.list_prompts()).prompts == []
            assert (await client.list_resources()).resources == []
            assert (await client.list_resource_templates()).resourceTemplates == []
            for tool in registry:
                assert tool.description
                assert tool.inputSchema["additionalProperties"] is False
                assert list(tool.inputSchema["properties"]) == signatures[tool.name]
                assert tool.outputSchema["type"] == "object"
                if tool.name == "window":
                    assert tool.inputSchema["required"] == ["x", "y", "radius"]
                    assert tool.inputSchema["properties"]["offset"]["default"] == 0
                    assert tool.inputSchema["properties"]["limit"]["default"] == 32
            first = await client.call_tool("brief", {})
            plan = first.structuredContent["result"]["default_plan"]
            assert plan == default
            request = [
                ("anchors", {}),
                ("window", dict(x=7, y=8.25, radius=3)),
                ("draft", {}),
                ("propose", dict(design={"parts": [], "tracks": []}, revision=2)),
                ("edit", dict(revision=2, values={"C103": "100n"})),
                ("self_test", dict(revision=2, plan=plan)),
                ("submit", dict(revision=2)),
            ]
            for name, args in request:
                reply = await client.call_tool(name, args)
                assert not reply.isError
                assert reply.structuredContent == _reply(result={"accepted": name})
                assert json.loads(reply.content[0].text) == reply.structuredContent
            assert calls == [
                ("brief", {}),
                request[0],
                ("window", dict(x=7, y=8.25, radius=3, offset=0, limit=32)),
                *request[2:],
            ]
            assert type(calls[2][1]["x"]) is int
            assert type(calls[2][1]["y"]) is float

    asyncio.run(exercise())


def test_protocol_errors_never_reach_the_session_or_echo_untrusted_arguments():
    calls = []

    def dispatch(name, args):
        calls.append((name, args))
        return _reply()

    async def exercise():
        async with create_connected_server_and_client_session(build(dispatch)) as client:
            for name, args in [
                ("brief", {"extra": "private-marker"}),
                ("anchors", {"workspace": "private-marker"}),
                ("window", {"x": True, "y": 1, "radius": 2}),
                ("window", {"x": "1", "y": 1, "radius": 2}),
                ("window", {"x": 1, "y": 1, "radius": 2, "offset": 1.0}),
                ("window", {"x": 1, "y": 1, "radius": 2, "limit": False}),
                ("draft", {"file": "private-marker"}),
                ("propose", {"revision": 2, "design": "{}"}),
                ("propose", {"revision": 2, "design": []}),
                ("edit", {"revision": 2, "values": {"R101": 22}}),
                ("edit", {"revision": 2, "values": "{}"}),
                ("edit", {"revision": 2, "values": {}, "parts": []}),
                ("self_test", {"revision": 2, "plan": "{}"}),
                ("self_test", {"revision": 2}),
                ("submit", {"revision": 2.0}),
                ("submit", {"revision": "2"}),
                ("submit", {"revision": True}),
                ("submit", {"revision": 2, "approve": True}),
            ]:
                reply = await client.call_tool(name, args)
                assert reply.isError and reply.structuredContent is None
                assert reply.content[0].text == "invalid_studio_arguments"
            for name in ("approve", "export", "read_file", "score"):
                reply = await client.call_tool(name, {})
                assert reply.isError and reply.content[0].text == "unknown_studio_tool"
        assert calls == []

    asyncio.run(exercise())


def test_application_error_is_a_receipt_and_adapter_errors_are_redacted_without_retries():
    denial = dict(ok=False, revision=3, state="draft", remaining=4, error="stale_revision")
    replies = [
        denial,
        RuntimeError("private-marker"),
        _reply(remaining="3"),
        _reply(ok=1),
        _reply(error="private-marker"),
        _reply(result=["private-marker"]),
        _reply(path="private-marker"),
        _reply(result={"bad": float("inf")}),
        denial | {"result": {}},
    ]
    calls = []

    def dispatch(name, args):
        reply = replies[len(calls)]
        calls.append((name, args))
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def exercise():
        async with create_connected_server_and_client_session(build(dispatch)) as client:
            rejection = await client.call_tool("submit", {"revision": 2})
            assert not rejection.isError and rejection.structuredContent == denial
            for index in range(1, len(replies)):
                reply = await client.call_tool("draft", {})
                code = "studio_callback_failed" if index == 1 else "invalid_studio_response"
                assert reply.isError and reply.content[0].text == code
                assert reply.structuredContent is None
        assert len(calls) == len(replies)

    asyncio.run(exercise())


def test_optional_head_is_preserved_on_both_receipt_types_and_checked_when_present():
    head = "9ceF" * 16
    success = _reply(head=head)
    denial = dict(
        ok=False, revision=2, state="draft", remaining=14, error="stale_revision", head=head
    )
    bad = [None, "a" * 63, "g" * 64, "0" * 65, 42]
    responses = iter([success, denial, *(_reply(head=value) for value in bad)])

    async def exercise():
        async with create_connected_server_and_client_session(
            build(lambda *_: next(responses))
        ) as client:
            for expected in (success, denial):
                reply = await client.call_tool("draft", {})
                assert not reply.isError and reply.structuredContent == expected
            for _ in bad:
                reply = await client.call_tool("draft", {})
                assert reply.isError and reply.content[0].text == "invalid_studio_response"

    asyncio.run(exercise())
