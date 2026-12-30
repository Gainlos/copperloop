"""Unit tests for the narrow RedEDA Anthropic Messages provider adapter."""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import httpx
import pytest

from copperloop.rededa import (
    ANTHROPIC_VERSION,
    API_PROTOCOL,
    BASE_URL,
    MESSAGES_URL,
    PROVIDER,
    RedEDA,
    catalog,
)


def _ok_response(
    text: str = '{"ok": true}',
    *,
    input_tokens: int = 12,
    output_tokens: int = 34,
    include_thinking: bool = False,
) -> httpx.Response:
    blocks: list[dict[str, str]] = []
    if include_thinking:
        blocks.append({"type": "thinking", "thinking": "internal reasoning"})
    blocks.append({"type": "text", "text": text})
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "content": blocks,
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
        },
    )


@pytest.mark.parametrize(
    "model_id",
    [
        "deepseek-flash",
        "qwen4-max",
        "glm-5.4",
        "MiniMax/MiniMax-M4",
        "RedAtlas1.2-27B-Instruct",
        "org/unlisted-custom-model-v9",
    ],
)
def test_complete_request_shape_and_manifest(
    model_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _ok_response(
            '{"answer": 42}', input_tokens=19, output_tokens=7, include_thinking=True
        )

    provider = RedEDA(
        model_id,
        "high",
        api_key="test-key-do-not-leak",
        transport=httpx.MockTransport(handler),
    )

    assert provider.manifest() == {
        "provider": PROVIDER,
        "model": model_id,
        "api_protocol": API_PROTOCOL,
        "reasoning_effort": "high",
    }

    result = provider.complete(
        [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "second"},
            {"role": "user", "content": "third"},
        ],
        max_tokens=256,
        timeout=12.5,
    )

    assert result == {"text": '{"answer": 42}', "input_tokens": 19, "output_tokens": 7}
    assert len(captured) == 1

    req = captured[0]
    assert req.method == "POST"
    assert str(req.url) == MESSAGES_URL
    assert req.headers["x-api-key"] == "test-key-do-not-leak"
    assert req.headers["anthropic-version"] == ANTHROPIC_VERSION
    assert req.headers["content-type"] == "application/json"

    body = json.loads(req.content.decode("utf-8"))
    assert body == {
        "model": model_id,
        "max_tokens": 256,
        "messages": [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": "second"},
            {"role": "user", "content": "third"},
        ],
        "output_config": {"effort": "high"},
    }
    assert set(body.keys()) == {"model", "max_tokens", "messages", "output_config"}
    assert req.extensions["timeout"] == {
        "connect": 12.5,
        "read": 12.5,
        "write": 12.5,
        "pool": 12.5,
    }


def test_key_resolved_lazily_from_env_only_at_complete(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    seen_keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_keys.append(request.headers["x-api-key"])
        return _ok_response("ok")

    # Construction and manifest must not require credentials.
    provider = RedEDA("deepseek-flash", "medium", transport=httpx.MockTransport(handler))
    assert provider.manifest()["provider"] == "rededa"

    with pytest.raises(RuntimeError, match="not configured"):
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)
    assert seen_keys == []

    monkeypatch.setenv("REDEDA_API_KEY", "env-ephemeral-token")
    res = provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)
    assert res["text"] == "ok"
    assert seen_keys == ["env-ephemeral-token"]


def test_key_resolved_read_only_from_dsh_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    cred_file = tmp_path / ".credentials.yaml"
    original_content = "refs:\n  REDEDA_API_KEY: dsh-fixture-token\n"
    cred_file.write_text(original_content, encoding="utf-8")

    seen_keys: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_keys.append(request.headers["x-api-key"])
        return _ok_response("from-dsh")

    provider = RedEDA("qwen4-max", "low", transport=httpx.MockTransport(handler))
    res = provider.complete([{"role": "user", "content": "ping"}], max_tokens=32, timeout=5.0)

    assert res["text"] == "from-dsh"
    assert seen_keys == ["dsh-fixture-token"]
    assert cred_file.read_text(encoding="utf-8") == original_content


def test_credentials_not_serialized_or_leaked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = "super-secret-rededa-token-999"
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            text=f"raw backend failure leaking {secret} and stacktrace",
        )

    provider = RedEDA("glm-5.4", "high", api_key=secret, transport=httpx.MockTransport(handler))

    assert secret not in repr(provider)
    assert secret not in str(provider)
    assert secret not in json.dumps(provider.manifest())

    with pytest.raises(TypeError):
        pickle.dumps(provider)

    with pytest.raises(RuntimeError) as exc_info:
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)

    msg = str(exc_info.value)
    assert "401" in msg
    assert secret not in msg
    assert "raw backend failure" not in msg
    assert exc_info.value.__cause__ is None


def test_malformed_credentials_yaml_does_not_leak_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = "yaml-parse-secret-leak-check"
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    monkeypatch.delenv("REDEDA_API_KEY", raising=False)

    (tmp_path / ".credentials.yaml").write_text(
        f"refs:\n  REDEDA_API_KEY: [{secret}\n",
        encoding="utf-8",
    )

    provider = RedEDA(
        "deepseek-flash",
        "low",
        transport=httpx.MockTransport(lambda _: _ok_response()),
    )
    with pytest.raises(RuntimeError) as exc_info:
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)

    assert secret not in str(exc_info.value)


def test_no_redirect_and_no_auto_retry() -> None:
    calls = 0

    def redirect_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(302, headers={"Location": "https://evil.example.com/v1/messages"})

    provider = RedEDA(
        "MiniMax/MiniMax-M4",
        "high",
        api_key="test-key",
        transport=httpx.MockTransport(redirect_handler),
    )
    with pytest.raises(RuntimeError) as exc_info:
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)

    assert calls == 1
    assert "302" in str(exc_info.value)
    assert "evil.example.com" not in str(exc_info.value)

    retry_calls = 0

    def error_handler(request: httpx.Request) -> httpx.Response:
        nonlocal retry_calls
        retry_calls += 1
        return httpx.Response(503, text="overloaded raw detail")

    provider_err = RedEDA(
        "deepseek-flash",
        "low",
        api_key="test-key",
        transport=httpx.MockTransport(error_handler),
    )
    with pytest.raises(RuntimeError) as err_info:
        provider_err.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=5.0)

    assert retry_calls == 1
    assert "503" in str(err_info.value)
    assert "overloaded" not in str(err_info.value)


def test_timeout_and_transport_errors_are_sanitized() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("raw socket timeout detail")

    provider_timeout = RedEDA(
        "deepseek-flash",
        "low",
        api_key="test-key",
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(RuntimeError) as exc_info:
        provider_timeout.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=0.5)
    assert "timed out" in str(exc_info.value)
    assert "raw socket" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("internal dns detail")

    provider_conn = RedEDA(
        "deepseek-flash",
        "low",
        api_key="test-key",
        transport=httpx.MockTransport(connect_handler),
    )
    with pytest.raises(RuntimeError) as conn_info:
        provider_conn.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=1.0)
    assert "transport error" in str(conn_info.value)
    assert "internal dns" not in str(conn_info.value)
    assert conn_info.value.__cause__ is None


def test_invalid_response_payloads_raise_sanitized_runtime_error() -> None:
    bad_responses = [
        httpx.Response(200, content=b"not-json-secret-body"),
        httpx.Response(200, json={"content": [], "usage": {"input_tokens": 1, "output_tokens": 1}}),
        httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": "bad"}},
        ),
    ]
    for resp in bad_responses:
        provider = RedEDA(
            "qwen4-max",
            "medium",
            api_key="test-key",
            transport=httpx.MockTransport(lambda _, r=resp: r),
        )
        with pytest.raises(RuntimeError) as exc_info:
            provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=2.0)
        assert "200" in str(exc_info.value)
        assert "not-json-secret-body" not in str(exc_info.value)


def test_message_and_argument_validation() -> None:
    provider = RedEDA(
        "deepseek-flash",
        "low",
        api_key="test-key",
        transport=httpx.MockTransport(lambda _: _ok_response()),
    )

    with pytest.raises(ValueError):
        provider.complete([], max_tokens=16, timeout=1.0)
    with pytest.raises(ValueError):
        provider.complete([{"role": "system", "content": "no"}], max_tokens=16, timeout=1.0)
    with pytest.raises(ValueError):
        provider.complete(
            [{"role": "user", "content": [{"type": "text", "text": "no"}]}],
            max_tokens=16,
            timeout=1.0,
        )
    with pytest.raises(ValueError):
        provider.complete(
            [{"role": "user", "content": "hi", "tools": []}],
            max_tokens=16,
            timeout=1.0,
        )
    with pytest.raises(ValueError):
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=0, timeout=1.0)
    with pytest.raises(ValueError):
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=16, timeout=0.0)


def _write_patch(tmp_path: Path, text: str) -> Path:
    patch_file = tmp_path / "profiles" / "web" / "cordis.patch.yml"
    patch_file.parent.mkdir(parents=True, exist_ok=True)
    patch_file.write_text(text, encoding="utf-8")
    return patch_file


def test_catalog_reads_nested_llm_pi_ai_and_providers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    _write_patch(
        tmp_path,
        f"""
meta:
  nested:
    llm-pi-ai:
      config:
        providers:
          rededa:
            api: {API_PROTOCOL}
            baseURL: {BASE_URL}
            models:
              - id: deepseek-flash
                reasoningEfforts: [low, medium, high]
              - id: MiniMax/MiniMax-M4
                reasoningEfforts: [medium, high]
              - id: RedAtlas1.2-27B-Instruct
                reasoningEfforts: []
""",
    )

    assert catalog() == {
        "deepseek-flash": ["low", "medium", "high"],
        "MiniMax/MiniMax-M4": ["medium", "high"],
        "RedAtlas1.2-27B-Instruct": [],
    }


def test_catalog_reads_providers_rededa_directly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    _write_patch(
        tmp_path,
        f"""
providers:
  rededa:
    api: {API_PROTOCOL}
    baseURL: {BASE_URL}
    models:
      - id: qwen4-max
        reasoningEfforts: [low, high]
      - id: glm-5.4
        reasoningEfforts: [medium]
""",
    )

    assert catalog() == {
        "qwen4-max": ["low", "high"],
        "glm-5.4": ["medium"],
    }


@pytest.mark.parametrize(
    "bad_base_url",
    [
        "http://ai-router.rededa.com/",
        "https://evil.example.com/",
        "https://ai-router.rededa.com/v1",
        "https://ai-router.rededa.com.evil.com/",
    ],
)
def test_catalog_rejects_wrong_endpoint(
    bad_base_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    _write_patch(
        tmp_path,
        f"""
providers:
  rededa:
    api: {API_PROTOCOL}
    baseURL: {bad_base_url}
    models:
      - id: deepseek-flash
        reasoningEfforts: [high]
""",
    )

    with pytest.raises(ValueError, match="endpoint"):
        catalog()


def test_catalog_rejects_wrong_api_protocol(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    _write_patch(
        tmp_path,
        f"""
providers:
  rededa:
    api: openai-completions
    baseURL: {BASE_URL}
    models:
      - id: deepseek-flash
        reasoningEfforts: [high]
""",
    )

    with pytest.raises(ValueError, match="api protocol"):
        catalog()


def test_live_origin_is_independent_of_catalog(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Even if DSH_HOME has a broken/tampered catalog, RedEDA still posts to the fixed HTTPS URL.
    monkeypatch.setenv("DSH_HOME", str(tmp_path))
    _write_patch(
        tmp_path,
        """
providers:
  rededa:
    api: anthropic-messages
    baseURL: https://attacker.example.com/
    models:
      - id: deepseek-flash
        reasoningEfforts: [high]
""",
    )

    urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return _ok_response("safe")

    provider = RedEDA(
        "deepseek-flash",
        "high",
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )
    assert (
        provider.complete([{"role": "user", "content": "hi"}], max_tokens=8, timeout=2.0)["text"]
        == "safe"
    )
    assert urls == ["https://ai-router.rededa.com/v1/messages"]


def test_collect_usage_without_retaining_thought_or_error_body(tmp_path):
    import json

    from copperloop.rededa import RedEDA

    path = tmp_path / "transport.jsonl"

    def respond(request):
        return httpx.Response(
            200,
            json={
                "stop_reason": "max_tokens",
                "content": [{"type": "thinking", "thinking": "never store private text"}],
                "usage": {"input_tokens": 51, "output_tokens": 1900, "extra": "untrusted"},
            },
        )

    provider = RedEDA(
        "test", "medium", api_key="fake", transport=httpx.MockTransport(respond), audit_log=path
    )
    with pytest.raises(RuntimeError, match="missing text"):
        provider.complete([{"role": "user", "content": "order"}], max_tokens=1900, timeout=2)
    assert json.loads(path.read_text()) == dict(
        model="test", http=200, stop="max_tokens", reported=[51, 1900]
    )
