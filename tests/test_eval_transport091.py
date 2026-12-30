"""Offline transport checks for the v0.9.1 RedEDA evaluation adapter."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from copperloop.rededa import MESSAGES_URL, RedEDA


def _ok_response(
    text: str = "ok",
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 12,
    output_tokens: int = 34,
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "stop_reason": stop_reason,
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    )


def test_provider_default_omits_output_config(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []
    audit = tmp_path / "transport.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _ok_response("checked")

    provider = RedEDA(
        "glm-5.4",
        "provider_default",
        api_key="fake",
        transport=httpx.MockTransport(handler),
        audit_log=audit,
    )
    result = provider.complete([{"role": "user", "content": "hi"}], max_tokens=6000, timeout=5.0)

    assert result["text"] == "checked"
    assert len(captured) == 1
    body = json.loads(captured[0].content.decode("utf-8"))
    assert body == {
        "model": "glm-5.4",
        "max_tokens": 6000,
        "messages": [{"role": "user", "content": "hi"}],
    }
    assert "output_config" not in body


def test_explicit_medium_preserves_output_config_effort(tmp_path: Path) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _ok_response()

    provider = RedEDA(
        "glm-5.4",
        "medium",
        api_key="fake",
        transport=httpx.MockTransport(handler),
        audit_log=tmp_path / "transport.jsonl",
    )
    provider.complete([{"role": "user", "content": "hi"}], max_tokens=6000, timeout=5.0)

    body = json.loads(captured[0].content.decode("utf-8"))
    assert set(body) == {"model", "max_tokens", "messages", "output_config"}
    assert body["output_config"] == {"effort": "medium"}


def test_slash_model_name_is_sent_unchanged(tmp_path: Path) -> None:
    model = "MiniMax/MiniMax-M4"
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _ok_response()

    provider = RedEDA(
        model,
        "medium",
        api_key="fake",
        transport=httpx.MockTransport(handler),
        audit_log=tmp_path / "transport.jsonl",
    )
    provider.complete([{"role": "user", "content": "hi"}], max_tokens=6000, timeout=5.0)

    assert str(captured[0].url) == MESSAGES_URL
    body = json.loads(captured[0].content.decode("utf-8"))
    assert body["model"] == model
    assert provider.manifest()["model"] == model


@pytest.mark.parametrize("status", [400, 502])
def test_error_status_is_not_retried_or_retained(status: int, tmp_path: Path) -> None:
    secret = "raw-upstream-sensitive-detail"
    calls = 0
    audit = tmp_path / "transport.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, text=f"upstream body contains {secret}")

    provider = RedEDA(
        "glm-5.4",
        "provider_default",
        api_key="fake",
        transport=httpx.MockTransport(handler),
        audit_log=audit,
    )
    with pytest.raises(RuntimeError) as exc_info:
        provider.complete(
            [{"role": "user", "content": "private prompt text"}],
            max_tokens=6000,
            timeout=5.0,
        )

    assert calls == 1
    assert str(status) in str(exc_info.value)
    assert secret not in str(exc_info.value)
    assert "private prompt text" not in str(exc_info.value)
    logged = json.loads(audit.read_text(encoding="utf-8"))
    assert logged == {"model": "glm-5.4", "http": status, "stop": "-", "reported": []}
    assert secret not in audit.read_text(encoding="utf-8")


def test_truncated_response_logs_only_known_fields(tmp_path: Path) -> None:
    private = "never retain private reasoning"
    audit = tmp_path / "transport.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "stop_reason": "max_tokens",
                "content": [{"type": "thinking", "thinking": private}],
                "usage": {
                    "input_tokens": 51,
                    "output_tokens": 6000,
                    "extra": "untrusted",
                },
            },
        )

    provider = RedEDA(
        "glm-5.4",
        "provider_default",
        api_key="fake",
        transport=httpx.MockTransport(handler),
        audit_log=audit,
    )
    with pytest.raises(RuntimeError, match="missing text"):
        provider.complete([{"role": "user", "content": "order"}], max_tokens=6000, timeout=5.0)

    text = audit.read_text(encoding="utf-8")
    logged = json.loads(text)
    assert logged == {
        "model": "glm-5.4",
        "http": 200,
        "stop": "max_tokens",
        "reported": [51, 6000],
    }
    assert set(logged) == {"model", "http", "stop", "reported"}
    assert private not in text
    assert "untrusted" not in text
