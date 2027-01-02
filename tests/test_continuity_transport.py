"""Only a synchronous mock callback behind the actual in-memory MCP protocol."""

import asyncio
import json

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from copperloop.blind.workorder import canonical
from copperloop.continuity.transport import MAX_BYTES, MAX_DEPTH, build, validate

META = dict(session="0" * 64, op_id="Test_0-9", previous="1a" * 32)
WINDOW = dict(x=1, y=-5.125, radius=0.5)


def _request(tool, **args):
    return dict(**META, tool=tool, args=args)


def _error(request):
    with pytest.raises(ValueError) as exc:
        validate(request)
    return str(exc.value)


def test_discovery_and_exact_normalization_for_all_operations():
    calls = []
    plan = {"steps": [{"start": 0, "on": True, "samples": [0.5, 1, None]}]}
    examples = {
        "brief": {},
        "anchors": {},
        "window": WINDOW,
        "draft": {},
        "propose": {"design": {"parts": [], "tracks": []}, "revision": 2},
        "edit": {"revision": 3, "values": {"R123": "12k"}},
        "self_test": {"revision": 4, "plan": plan},
        "submit": {"revision": 4},
    }

    def dispatch(request):
        calls.append(request)
        return {"receipt": {"n": len(calls), "content": plan}, "status": "stored"}

    async def exercise():
        server = build(dispatch)
        assert isinstance(server, FastMCP)
        async with create_connected_server_and_client_session(server) as client:
            tools = (await client.list_tools()).tools
            assert [t.name for t in tools] == list(examples)
            assert not (await client.list_resources()).resources
            assert not (await client.list_resource_templates()).resourceTemplates
            assert not (await client.list_prompts()).prompts
            for i, tool in enumerate(tools, 1):
                schema = tool.inputSchema
                supplied = META | examples[tool.name] | {"op_id": f"req-{i}"}
                assert tool.description and schema["additionalProperties"] is False
                assert set(schema["required"]) == supplied.keys()
                assert tool.outputSchema == {"type": "object"}
                if tool.name == "window":
                    assert schema["properties"]["limit"]["default"] == 32
                    assert schema["properties"]["offset"]["default"] == 0
                response = await client.call_tool(tool.name, supplied)
                assert not response.isError
                assert json.loads(response.content[0].text) == response.structuredContent
                assert response.structuredContent == {
                    "receipt": {"n": i, "content": plan},
                    "status": "stored",
                }
                expected = _request(tool.name, **examples[tool.name]) | {"op_id": f"req-{i}"}
                if tool.name == "window":
                    expected["args"].update(offset=0, limit=32)
                assert calls[-1] == expected == validate(expected)
            assert len(calls) == 8
            assert type(calls[2]["args"]["x"]) is int
            assert type(calls[2]["args"]["y"]) is float

    asyncio.run(exercise())


def test_transport_and_controller_agree_on_redacted_field_errors_without_dispatch():
    calls = []
    marker = "private-marker"
    failures = [
        (marker, {}, "request.tool.unknown"),
        ("draft", {marker: True}, "draft.args.unexpected_field"),
        ("brief", {"op_id": "!" + marker}, "brief.op_id.invalid_format"),
        ("anchors", {"session": marker}, "anchors.session.invalid_format"),
        ("draft", {"previous": True}, "draft.previous.expected_string"),
        ("window", WINDOW | {"x": True}, "window.x.expected_number"),
        ("window", WINDOW | {"radius": "1"}, "window.radius.expected_number"),
        ("window", WINDOW | {"offset": 1.0}, "window.offset.expected_integer"),
        ("window", WINDOW | {"limit": False}, "window.limit.expected_integer"),
        ("propose", {"design": "{}", "revision": 0}, "propose.design.expected_object"),
        ("edit", {"revision": 0, "values": {marker: 1}}, "edit.values.expected_string"),
        ("self_test", {"revision": 1}, "self_test.plan.required"),
        ("self_test", {"revision": 1, "plan": "[]"}, "self_test.plan.expected_object"),
        ("submit", {"revision": 1.0}, "submit.revision.expected_integer"),
        ("submit", {"revision": True}, "submit.revision.expected_integer"),
        ("submit", {"revision": "2"}, "submit.revision.expected_integer"),
        ("submit", {"revision": 0, "approve": True}, "submit.args.unexpected_field"),
    ]

    async def exercise():
        async with create_connected_server_and_client_session(build(calls.append)) as client:
            for tool, kwargs, expected in failures:
                fields = META | kwargs
                response = await client.call_tool(tool, fields)
                assert response.isError and response.structuredContent is None
                assert response.content[0].text == expected
                meta = {key: fields.pop(key) for key in META}
                assert _error(dict(**meta, tool=tool, args=fields)) == expected
            for key in META:
                fields = META.copy()
                del fields[key]
                response = await client.call_tool("draft", fields)
                assert response.isError and response.content[0].text == f"draft.{key}.required"
        assert not calls

    asyncio.run(exercise())


def test_strict_envelope_and_identifier_boundaries():
    req = _request("draft")
    for op_id in ("-", "a" * 48, "A_B-C_0"):
        assert validate(req | {"op_id": op_id})["op_id"] == op_id
    for op_id in ("", "a" * 49, "é", "a\n", "123 ", "A/B", "Ａ", "a.", "a\x00"):
        assert _error(req | {"op_id": op_id}) == "draft.op_id.invalid_format"
    for key in ("session", "previous"):
        for bad in ("", "B" * 64, "9" * 63, "0" * 65, "a" * 64 + "\n", "z" * 64):
            assert _error(req | {key: bad}) == f"draft.{key}.invalid_format"
    for bad in (None, [], "{}", {"tool": {}}, req | {"args": []}):
        assert _error(bad).endswith(("expected_object", "unknown"))
    for key in (*META, "tool", "args"):
        assert _error(req | {"args": {key: "secret"}}) == "draft.args.unexpected_field"
    assert _error(req | {"file": "/secret"}) == "draft.request.unexpected_field"


def test_normalization_copies_nested_json_and_enforces_exact_canonical_size():
    req = _request("self_test", revision=0, plan={"x": [1, 2]})
    normalized = validate(req)
    normalized["args"]["plan"]["x"].append(3)
    assert req["args"]["plan"]["x"] == [1, 2]
    assert validate(_request("window", **WINDOW))["args"] == WINDOW | {"offset": 0, "limit": 32}

    req = _request("propose", revision=0, design={"notes": "中文"})
    req["args"]["design"]["notes"] += "a" * (MAX_BYTES - len(canonical(req)))
    assert len(canonical(validate(req))) == 80_000
    req["args"]["design"]["notes"] += "a"
    assert _error(req) == "propose.request.too_large"


def test_excessive_nesting_cycles_non_json_and_nonfinite_numbers_are_rejected():
    loop = []
    loop.append(loop)
    nested = []
    for _ in range(MAX_DEPTH):
        nested = [nested]
    bad = [
        (loop, "too_deep"),
        (nested, "too_deep"),
        ({0: "secret"}, "expected_string_key"),
        ((1, 2), "expected_json"),
        (b"secret", "expected_json"),
        ("\udc00", "invalid_unicode"),
        ({"secret": [float("inf")]}, "nonfinite"),
        (float("-inf"), "nonfinite"),
        (float("nan"), "nonfinite"),
    ]
    for value, error in bad:
        req = _request("propose", revision=0, design={"private-marker": value})
        assert _error(req) == f"propose.design.{error}"
    assert _error(_request("window", x=0, y=0, radius=float("nan"))) == "window.radius.nonfinite"


def test_business_denial_roundtrips_and_transport_never_retries_after_dispatch():
    denial = {"ok": False, "error": "stale_session", "receipt": {"op_id": "a", "committed": False}}
    bad = [None, ["private-marker"], {0: "private-marker"}, {"private-marker": float("nan")}]
    sequence = iter([denial, RuntimeError("private-marker"), *bad])
    calls = []

    def dispatch(req):
        calls.append(req)
        reply = next(sequence)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def exercise():
        async with create_connected_server_and_client_session(build(dispatch)) as client:
            reply = await client.call_tool("draft", META)
            assert not reply.isError and reply.structuredContent == denial
            for i in range(1 + len(bad)):
                reply = await client.call_tool("draft", META)
                code = "dispatch.failed" if not i else "reply.invalid"
                assert reply.isError and reply.structuredContent is None
                assert reply.content[0].text == f"protocol_error.{code}"
                assert len(calls) == i + 2

    asyncio.run(exercise())
