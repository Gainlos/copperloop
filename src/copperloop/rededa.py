"""Narrow RedEDA provider adapter for Anthropic Messages over fixed HTTPS."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import httpx
import yaml

PROVIDER = "rededa"
API_PROTOCOL = "anthropic-messages"
BASE_URL = "https://ai-router.rededa.com/"
MESSAGES_URL = "https://ai-router.rededa.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

_ALLOWED_ROLES = frozenset({"user", "assistant"})


def _dsh_home() -> Path:
    return Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh").expanduser()


def _read_dsh_api_key() -> str | None:
    cred_path = _dsh_home() / ".credentials.yaml"
    try:
        data = yaml.safe_load(cred_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        refs = data.get("refs")
        if not isinstance(refs, dict):
            return None
        key = refs.get("REDEDA_API_KEY")
        if isinstance(key, str) and key.strip():
            return key.strip()
    except (OSError, UnicodeError, yaml.YAMLError, KeyError, TypeError):
        pass  # YAML diagnostics can contain the entire credential line.
    return None


def _is_non_bool_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _find_rededa_provider_mappings(node: Any, seen: set[int], out: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        candidates: list[Any] = []

        # Nested llm-pi-ai.config.providers.rededa
        llm_pi_ai = node.get("llm-pi-ai")
        if isinstance(llm_pi_ai, dict):
            config = llm_pi_ai.get("config")
            if isinstance(config, dict):
                providers = config.get("providers")
                if isinstance(providers, dict) and "rededa" in providers:
                    candidates.append(providers["rededa"])

        # Dotted llm-pi-ai.config.providers.rededa
        if "llm-pi-ai.config.providers.rededa" in node:
            candidates.append(node["llm-pi-ai.config.providers.rededa"])

        # Nested providers.rededa
        providers = node.get("providers")
        if isinstance(providers, dict) and "rededa" in providers:
            candidates.append(providers["rededa"])

        # Dotted providers.rededa
        if "providers.rededa" in node:
            candidates.append(node["providers.rededa"])

        for candidate in candidates:
            if isinstance(candidate, dict):
                obj_id = id(candidate)
                if obj_id not in seen:
                    seen.add(obj_id)
                    out.append(candidate)

        for value in node.values():
            _find_rededa_provider_mappings(value, seen, out)
    elif isinstance(node, list):
        for item in node:
            _find_rededa_provider_mappings(item, seen, out)


def catalog() -> dict[str, list[str]]:
    """Read-only model catalog from ${DSH_HOME:-~/.dsh}/profiles/web/cordis.patch.yml."""
    patch_path = _dsh_home() / "profiles" / "web" / "cordis.patch.yml"
    try:
        raw = patch_path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
    except (OSError, UnicodeError, yaml.YAMLError):
        raise RuntimeError("Unable to read RedEDA catalog") from None

    mappings: list[dict[str, Any]] = []
    _find_rededa_provider_mappings(data, set(), mappings)
    if not mappings:
        raise ValueError("RedEDA provider mapping not found in catalog")

    result: dict[str, list[str]] = {}
    for mapping in mappings:
        if mapping.get("api") != API_PROTOCOL:
            raise ValueError("Unsupported RedEDA catalog api protocol")
        if mapping.get("baseURL") != BASE_URL:
            raise ValueError("Unsupported RedEDA catalog endpoint")

        models = mapping.get("models")
        if not isinstance(models, list):
            raise ValueError("Invalid RedEDA catalog models list")

        for entry in models:
            if not isinstance(entry, dict):
                raise ValueError("Invalid RedEDA catalog model entry")
            model_id = entry.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                raise ValueError("Invalid RedEDA catalog model id")

            efforts = entry.get("reasoningEfforts")
            if isinstance(efforts, dict):
                efforts = list(efforts)
            if efforts is None:
                parsed_efforts: list[str] = []
            elif isinstance(efforts, list) and all(
                isinstance(e, str) and bool(e.strip()) for e in efforts
            ):
                parsed_efforts = list(efforts)
            else:
                raise ValueError("Invalid RedEDA catalog reasoningEfforts")

            result[model_id] = parsed_efforts

    return result


class RedEDA:
    """Synchronous Anthropic Messages client pinned to the RedEDA HTTPS endpoint."""

    def __init__(
        self,
        model: str,
        reasoning_effort: str,
        *,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
        audit_log: Path | None = None,
    ) -> None:
        if not isinstance(model, str) or not model.strip() or model != model.strip():
            raise ValueError("model must be a non-empty string without surrounding whitespace")
        if (
            not isinstance(reasoning_effort, str)
            or not reasoning_effort.strip()
            or reasoning_effort != reasoning_effort.strip()
        ):
            raise ValueError(
                "reasoning_effort must be a non-empty string without surrounding whitespace"
            )
        if api_key is not None and (not isinstance(api_key, str) or not api_key.strip()):
            raise ValueError("api_key must be a non-empty string when provided")

        self._model = model
        self._reasoning_effort = reasoning_effort
        self._api_key = api_key.strip() if api_key is not None else None
        self._transport = transport
        self._audit_log = audit_log

    @property
    def model(self) -> str:
        return self._model

    @property
    def reasoning_effort(self) -> str:
        return self._reasoning_effort

    def __repr__(self) -> str:
        return f"RedEDA(model={self._model!r}, reasoning_effort={self._reasoning_effort!r})"

    def __getstate__(self) -> Any:
        raise TypeError("RedEDA instances cannot be serialized")

    def manifest(self) -> dict[str, str]:
        return {
            "provider": PROVIDER,
            "model": self._model,
            "api_protocol": API_PROTOCOL,
            "reasoning_effort": self._reasoning_effort,
        }

    def _resolve_api_key(self) -> str:
        if self._api_key is not None:
            return self._api_key
        env_key = os.environ.get("REDEDA_API_KEY")
        if isinstance(env_key, str) and env_key.strip():
            return env_key.strip()
        dsh_key = _read_dsh_api_key()
        if dsh_key is not None:
            return dsh_key
        raise RuntimeError("RedEDA API key is not configured")

    @staticmethod
    def _validate_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
        if not isinstance(messages, list) or not messages:
            raise ValueError("messages must be a non-empty list")
        normalized: list[dict[str, str]] = []
        for msg in messages:
            if not isinstance(msg, dict) or set(msg.keys()) != {"role", "content"}:
                raise ValueError("Each message must be a dict with only 'role' and 'content'")
            role = msg["role"]
            content = msg["content"]
            if role not in _ALLOWED_ROLES:
                raise ValueError("Message role must be 'user' or 'assistant'")
            if not isinstance(content, str):
                raise ValueError("Message content must be plain text")
            normalized.append({"role": role, "content": content})
        return normalized

    def _record(self, status: int, payload=None) -> None:
        """Whitelist metadata, including any charged generation without a text block."""
        if self._audit_log is None:
            return
        data = payload if isinstance(payload, dict) else {}
        usage = data.get("usage")
        stop = data.get("stop_reason")
        counts = []
        if isinstance(usage, dict):
            pair = [usage.get(key) for key in ("input_tokens", "output_tokens")]
            if all(type(n) is int and n >= 0 for n in pair):
                counts = pair
        row = dict(
            model=self.model,
            http=status,
            stop=stop
            if stop in ("end_turn", "max_tokens", "stop_sequence", "tool_use", "refusal")
            else "-",
            reported=counts,
        )
        with self._audit_log.open("a", encoding="utf-8") as log:
            log.write(json.dumps(row) + "\n")

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int,
        timeout: float,
    ) -> dict[str, Any]:
        validated_messages = self._validate_messages(messages)
        if not _is_non_bool_int(max_tokens) or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer")
        if (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be a positive finite number")

        api_key = self._resolve_api_key()
        payload = {
            "model": self._model,
            "max_tokens": max_tokens,
            "messages": validated_messages,
        }
        if self._reasoning_effort != "provider_default":
            payload["output_config"] = {"effort": self._reasoning_effort}
        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        transport = (
            self._transport if self._transport is not None else httpx.HTTPTransport(retries=0)
        )

        try:
            with httpx.Client(
                transport=transport,
                follow_redirects=False,
                timeout=httpx.Timeout(float(timeout)),
                trust_env=False,
            ) as client:
                response = client.post(MESSAGES_URL, headers=headers, json=payload)
        except httpx.TimeoutException:
            raise RuntimeError("RedEDA request timed out") from None
        except httpx.HTTPError:
            raise RuntimeError("RedEDA request failed due to transport error") from None

        if response.status_code != 200:
            self._record(response.status_code)
            raise RuntimeError(f"RedEDA request failed with HTTP {response.status_code}")

        try:
            data = response.json()
        except ValueError:
            self._record(200)
            raise RuntimeError("RedEDA returned invalid JSON (HTTP 200)") from None

        self._record(200, data)
        if not isinstance(data, dict):
            raise RuntimeError("RedEDA returned unexpected payload (HTTP 200)")

        content = data.get("content")
        if not isinstance(content, list):
            raise RuntimeError("RedEDA response missing content blocks (HTTP 200)")

        text_parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                raise RuntimeError("RedEDA response contains invalid content block (HTTP 200)")
            if block.get("type") == "text":
                text_value = block.get("text")
                if not isinstance(text_value, str):
                    raise RuntimeError("RedEDA response contains invalid text block (HTTP 200)")
                text_parts.append(text_value)

        if not text_parts:
            raise RuntimeError("RedEDA response missing text content (HTTP 200)")

        usage = data.get("usage")
        if not isinstance(usage, dict):
            raise RuntimeError("RedEDA response missing usage metadata (HTTP 200)")

        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        if (
            not _is_non_bool_int(input_tokens)
            or input_tokens < 0
            or not _is_non_bool_int(output_tokens)
            or output_tokens < 0
        ):
            raise RuntimeError("RedEDA response missing valid token counts (HTTP 200)")

        return {
            "text": "".join(text_parts),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
