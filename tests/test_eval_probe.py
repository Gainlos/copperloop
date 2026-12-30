"""Offline unit tests for the two-turn MCP evaluation probe."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from copperloop.evaluation import probe as eval_probe
from copperloop.evaluation.probe import MAX_TOKENS, TIMEOUT_S, probe
from copperloop.evaluation.spatial import inspect, solve
from copperloop.rededa import API_PROTOCOL, PROVIDER, RedEDA

EVENT_KEYS = {"tool", "args", "reply", "input_tokens", "output_tokens"}


def rect(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def make_view() -> dict[str, Any]:
    return {
        "brief": {
            "ends": [[0.0, 0.0], [2.0, 1.0]],
            "window": [-1.0, -1.0, 3.0, 2.0],
            "width_mm": 0.25,
            "length_limit_mm": 10.0,
            "gap_limit_mm": 1.0,
            "start": [[0.0, 0.0], [1.0, 0.0], [2.0, 1.0]],
            "pads": [
                [rect(-0.2, -0.2, 0.2, 0.2)],
                [rect(1.8, 0.8, 2.2, 1.2)],
            ],
        },
        "reference": [[rect(-1.0, -1.0, 3.0, 2.0)]],
        "blocked": [[rect(0.8, -0.1, 1.2, 0.3)]],
        "witness": {"private": "SECRET-WITNESS-DO-NOT-LEAK"},
    }


@pytest.fixture
def view() -> dict[str, Any]:
    return make_view()


def action(tool: str, **args: Any) -> str:
    return json.dumps({"tool": tool, **args}, separators=(",", ":"))


def answer(
    text: str, input_tokens: int = 10, output_tokens: int = 2, **extra: Any
) -> dict[str, Any]:
    return {
        "text": text,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        **extra,
    }


def ok_http(
    text: str,
    *,
    input_tokens: int = 15,
    output_tokens: int = 6,
    thinking: str | None = None,
) -> httpx.Response:
    blocks: list[dict[str, str]] = []
    if thinking is not None:
        blocks.append({"type": "thinking", "thinking": thinking})
    blocks.append({"type": "text", "text": text})
    return httpx.Response(
        200,
        json={
            "id": "msg_probe",
            "type": "message",
            "role": "assistant",
            "content": blocks,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    )


class FakeModel:
    def __init__(self, responses: list[Any], *, model: str = "deepseek-flash", effort: str = "max"):
        self.responses = list(responses)
        self._manifest = {
            "provider": PROVIDER,
            "model": model,
            "api_protocol": API_PROTOCOL,
            "reasoning_effort": effort,
        }
        self.histories: list[list[dict[str, str]]] = []
        self.options: list[dict[str, Any]] = []

    def manifest(self) -> dict[str, str]:
        return dict(self._manifest)

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        timeout: float,
    ) -> Any:
        self.histories.append([dict(m) for m in messages])
        self.options.append({"max_tokens": max_tokens, "timeout": timeout})
        assert self.responses, "unexpected extra model.complete call"
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, str):
            return answer(item)
        return item


def test_probe_passes_two_turn_mcp_and_retains_no_prose(view: dict[str, Any]) -> None:
    model = FakeModel(
        [
            answer(
                '```json\n{"tool": "inspect_window", "area": "both"}\n```',
                input_tokens=120,
                output_tokens=14,
                reasoning="SECRET-REASONING-1",
            ),
            answer(
                action("propose_route"),
                input_tokens=340,
                output_tokens=8,
                reasoning="SECRET-REASONING-2",
            ),
        ]
    )

    result = asyncio.run(probe(model, view))

    assert result == {
        **model.manifest(),
        "passed": True,
        "events": [
            {
                "tool": "inspect_window",
                "args": {"area": "both"},
                "reply": inspect(view, "both"),
                "input_tokens": 120,
                "output_tokens": 14,
            },
            {
                "tool": "propose_route",
                "args": {},
                "reply": {"waypoints": solve(view)},
                "input_tokens": 340,
                "output_tokens": 8,
            },
        ],
        "error": None,
    }
    assert all(set(ev.keys()) == EVENT_KEYS for ev in result["events"])
    assert model.options == [
        {"max_tokens": MAX_TOKENS, "timeout": TIMEOUT_S},
        {"max_tokens": MAX_TOKENS, "timeout": TIMEOUT_S},
    ]
    assert MAX_TOKENS == 6000 and TIMEOUT_S == 100

    assert len(model.histories) == 2
    assert [m["role"] for m in model.histories[0]] == ["user"]
    _, first_payload = model.histories[0][0]["content"].rsplit("\n", 1)
    assert json.loads(first_payload) == view["brief"]
    assert "SECRET-WITNESS" not in model.histories[0][0]["content"]

    assert [m["role"] for m in model.histories[1]] == ["user", "assistant", "user"]
    assert model.histories[1][1]["content"] == '{"tool":"inspect_window","area":"both"}'
    _, second_payload = model.histories[1][2]["content"].rsplit("\n", 1)
    assert json.loads(second_payload) == inspect(view, "both")

    serialized = json.dumps(result)
    assert "SECRET-WITNESS" not in serialized
    assert "SECRET-REASONING" not in serialized
    assert "```" not in serialized


def test_probe_with_rededa_mock_transport_passes_without_leaking_secrets(
    view: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = "sk-rededa-never-leak-123"
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    replies = [
        ok_http(
            action("inspect_window", area="both"),
            input_tokens=88,
            output_tokens=11,
            thinking="PRIVATE-THINKING-TURN-1",
        ),
        ok_http(
            action("propose_route"),
            input_tokens=210,
            output_tokens=9,
            thinking="PRIVATE-THINKING-TURN-2",
        ),
    ]
    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        return replies.pop(0)

    provider = RedEDA(
        "qwen4-max",
        "medium",
        api_key=secret,
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(probe(provider, view))

    assert result["passed"] is True
    assert result["error"] is None
    assert result["provider"] == PROVIDER
    assert result["model"] == "qwen4-max"
    assert result["api_protocol"] == API_PROTOCOL
    assert result["reasoning_effort"] == "medium"
    assert [ev["tool"] for ev in result["events"]] == ["inspect_window", "propose_route"]
    assert result["events"][0]["reply"] == inspect(view, "both")
    assert result["events"][1]["reply"] == {"waypoints": solve(view)}
    assert len(seen_bodies) == 2
    assert seen_bodies[0]["max_tokens"] == 6000
    assert seen_bodies[1]["max_tokens"] == 6000

    dumped = json.dumps(result)
    assert secret not in dumped
    assert "PRIVATE-THINKING" not in dumped


@pytest.mark.parametrize(
    ("first_reply", "expected_error"),
    [
        (action("inspect_window", area="blocked"), "unexpected_action"),
        (action("inspect_window", area="reference"), "unexpected_action"),
        (action("propose_route"), "unexpected_action"),
        (action("submit", waypoints=[]), "unexpected_action"),
        ("Sure! Let me explain my reasoning before acting.", "invalid_action"),
        ('{"tool":"inspect_window","area":"both","extra":1}', "invalid_action"),
    ],
)
def test_step1_rejects_without_injection_or_retry(
    view: dict[str, Any], first_reply: str, expected_error: str
) -> None:
    model = FakeModel([answer(first_reply, input_tokens=40, output_tokens=15)])

    result = asyncio.run(probe(model, view))

    assert result["passed"] is False
    assert result["events"] == []
    assert result["error"] == expected_error
    assert len(model.histories) == 1
    assert "explain my reasoning" not in json.dumps(result)


@pytest.mark.parametrize(
    ("second_reply", "expected_error"),
    [
        (action("inspect_window", area="both"), "unexpected_action"),
        (action("submit", waypoints=[[1.0, 0.0]]), "unexpected_action"),
        ('{"tool":"propose_route","extra":true}', "invalid_action"),
        ("Here is some verbose prose instead of JSON.", "invalid_action"),
    ],
)
def test_step2_rejects_without_injection_or_retry(
    view: dict[str, Any], second_reply: str, expected_error: str
) -> None:
    model = FakeModel(
        [
            answer(action("inspect_window", area="both"), input_tokens=50, output_tokens=7),
            answer(second_reply, input_tokens=90, output_tokens=12),
        ]
    )

    result = asyncio.run(probe(model, view))

    assert result["passed"] is False
    assert result["error"] == expected_error
    assert len(model.histories) == 2
    assert len(result["events"]) == 1
    assert result["events"][0] == {
        "tool": "inspect_window",
        "args": {"area": "both"},
        "reply": inspect(view, "both"),
        "input_tokens": 50,
        "output_tokens": 7,
    }
    assert "verbose prose" not in json.dumps(result)


@pytest.mark.parametrize("status", [302, 401, 429, 500, 503])
def test_rededa_http_status_errors_map_to_safe_codes_without_retry(
    view: dict[str, Any], status: int
) -> None:
    secret = "secret-token-http-check"
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            status,
            text=f"raw backend body with {secret}",
            headers={"Location": "https://evil.example.com/"},
        )

    provider = RedEDA(
        "glm-5.4",
        "medium",
        api_key=secret,
        transport=httpx.MockTransport(handler),
    )

    result = asyncio.run(probe(provider, view))

    assert calls == 1
    assert result["passed"] is False
    assert result["events"] == []
    assert result["error"] == f"http_{status}"
    dumped = json.dumps(result)
    assert secret not in dumped
    assert "raw backend body" not in dumped
    assert "evil.example.com" not in dumped


def test_rededa_timeout_transport_and_http200_errors_are_sanitized(
    view: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("raw socket timeout detail")

    r_timeout = asyncio.run(
        probe(
            RedEDA(
                "deepseek-flash", "max", api_key="k", transport=httpx.MockTransport(raise_timeout)
            ),
            view,
        )
    )
    assert r_timeout["passed"] is False
    assert r_timeout["error"] == "timeout"
    assert "raw socket" not in json.dumps(r_timeout)

    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("internal dns secret")

    r_transport = asyncio.run(
        probe(
            RedEDA(
                "deepseek-flash", "max", api_key="k", transport=httpx.MockTransport(raise_connect)
            ),
            view,
        )
    )
    assert r_transport["passed"] is False
    assert r_transport["error"] == "transport_error"
    assert "internal dns" not in json.dumps(r_transport)

    def thinking_only(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stop_reason": "max_tokens",
                "content": [{"type": "thinking", "thinking": "PRIVATE-CHAIN-OF-THOUGHT"}],
                "usage": {"input_tokens": 50, "output_tokens": 6000},
            },
        )

    r_no_text = asyncio.run(
        probe(
            RedEDA(
                "deepseek-flash", "max", api_key="k", transport=httpx.MockTransport(thinking_only)
            ),
            view,
        )
    )
    assert r_no_text["passed"] is False
    assert r_no_text["error"] == "missing_text_http_200"
    assert "PRIVATE-CHAIN-OF-THOUGHT" not in json.dumps(r_no_text)

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>raw secret error</html>")

    r_bad_json = asyncio.run(
        probe(
            RedEDA("deepseek-flash", "max", api_key="k", transport=httpx.MockTransport(bad_json)),
            view,
        )
    )
    assert r_bad_json["passed"] is False
    assert r_bad_json["error"] == "invalid_response_http_200"
    assert "raw secret error" not in json.dumps(r_bad_json)

    # Missing API key without touching real user credentials.
    r_no_key = asyncio.run(
        probe(
            RedEDA("deepseek-flash", "max", transport=httpx.MockTransport(bad_json)),
            view,
        )
    )
    assert r_no_key["passed"] is False
    assert r_no_key["error"] == "missing_api_key"


def test_arbitrary_exception_and_malformed_model_response_are_sanitized(
    view: dict[str, Any],
) -> None:
    model_exc = FakeModel([RuntimeError("LEAKED-RAW-ERROR sk-secret-999")])
    res_exc = asyncio.run(probe(model_exc, view))
    assert res_exc["passed"] is False
    assert res_exc["events"] == []
    assert res_exc["error"] == "provider_error"
    assert "LEAKED-RAW-ERROR" not in json.dumps(res_exc)
    assert "sk-secret-999" not in json.dumps(res_exc)

    for bad in (
        None,
        ["not", "a", "dict"],
        {"text": action("inspect_window", area="both")},
        {"text": action("inspect_window", area="both"), "input_tokens": True, "output_tokens": 1},
        {"text": action("inspect_window", area="both"), "input_tokens": -1, "output_tokens": 1},
    ):
        res_bad = asyncio.run(probe(FakeModel([bad]), view))
        assert res_bad["passed"] is False
        assert res_bad["events"] == []
        assert res_bad["error"] == "invalid_response"


def test_step2_provider_error_preserves_step1_event_without_retry(view: dict[str, Any]) -> None:
    model = FakeModel(
        [
            answer(action("inspect_window", area="both"), input_tokens=31, output_tokens=5),
            TimeoutError("raw internal timeout detail"),
        ]
    )

    result = asyncio.run(probe(model, view))

    assert result["passed"] is False
    assert result["error"] == "timeout"
    assert len(model.histories) == 2
    assert len(result["events"]) == 1
    assert result["events"][0]["tool"] == "inspect_window"
    assert "raw internal" not in json.dumps(result)


def test_mcp_reply_mismatch_and_mcp_error(
    view: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def bad_inspect_server(v: dict[str, Any], hybrid: bool) -> FastMCP:
        mcp = FastMCP("Bad inspect", log_level="ERROR")

        @mcp.tool()
        def inspect_window(area: str) -> dict[str, Any]:
            return {"reference": [], "blocked": []}

        return mcp

    monkeypatch.setattr(eval_probe, "server", bad_inspect_server)
    model1 = FakeModel([answer(action("inspect_window", area="both"), 10, 2)])
    res1 = asyncio.run(probe(model1, view))
    assert res1["passed"] is False
    assert res1["error"] == "inspect_mismatch"
    assert len(model1.histories) == 1
    assert len(res1["events"]) == 1
    assert res1["events"][0]["reply"] == {"reference": [], "blocked": []}

    def bad_propose_server(v: dict[str, Any], hybrid: bool) -> FastMCP:
        mcp = FastMCP("Bad propose", log_level="ERROR")

        @mcp.tool()
        def inspect_window(area: str) -> dict[str, Any]:
            return inspect(v, area)

        @mcp.tool()
        def propose_route() -> dict[str, Any]:
            return {"waypoints": [[99.0, 99.0]]}

        return mcp

    monkeypatch.setattr(eval_probe, "server", bad_propose_server)
    model2 = FakeModel(
        [
            answer(action("inspect_window", area="both"), 10, 2),
            answer(action("propose_route"), 20, 3),
        ]
    )
    res2 = asyncio.run(probe(model2, view))
    assert res2["passed"] is False
    assert res2["error"] == "propose_mismatch"
    assert len(res2["events"]) == 2
    assert res2["events"][1]["reply"] == {"waypoints": [[99.0, 99.0]]}

    def failing_server(v: dict[str, Any], hybrid: bool) -> FastMCP:
        mcp = FastMCP("Failing", log_level="ERROR")

        @mcp.tool()
        def inspect_window(area: str) -> dict[str, Any]:
            raise RuntimeError("INTERNAL-MCP-SECRET")

        return mcp

    monkeypatch.setattr(eval_probe, "server", failing_server)
    res3 = asyncio.run(
        probe(FakeModel([answer(action("inspect_window", area="both"), 10, 2)]), view)
    )
    assert res3["passed"] is False
    assert res3["error"] == "mcp_error"
    assert res3["events"] == []
    assert "INTERNAL-MCP-SECRET" not in json.dumps(res3)


def test_independent_conversations_across_runs(view: dict[str, Any]) -> None:
    model = FakeModel(
        [
            answer(action("inspect_window", area="both"), 10, 1),
            answer(action("propose_route"), 20, 2),
            answer(action("inspect_window", area="both"), 30, 3),
            answer(action("propose_route"), 40, 4),
        ]
    )

    first = asyncio.run(probe(model, view))
    second = asyncio.run(probe(model, view))

    assert first["passed"] is True and second["passed"] is True
    assert len(model.histories) == 4
    assert len(model.histories[0]) == 1
    assert len(model.histories[1]) == 3
    assert len(model.histories[2]) == 1
    assert len(model.histories[3]) == 3
