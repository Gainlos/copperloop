"""Minimal two-turn MCP tool-use probe for an explicit RedEDA-like provider."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from .session import LIMITS, compact, parse_action
from .spatial import inspect, server, solve

MAX_TOKENS = 6000
TIMEOUT_S = LIMITS["timeout_s"]

STEP1_PROMPT = (
    "Reply with JSON only and no explanations. "
    'Inspect both maps for this board window by emitting {"tool":"inspect_window","area":"both"}.'
)
STEP2_PROMPT = (
    "Reply with JSON only and no explanations. "
    'Request a route suggestion by emitting {"tool":"propose_route"} with no extra keys.'
)

_HTTP_ERROR_RE = re.compile(r"^RedEDA request failed with HTTP ([1-5][0-9]{2})$")
_HTTP_200_INVALID_MESSAGES = frozenset(
    {
        "RedEDA returned invalid JSON (HTTP 200)",
        "RedEDA returned unexpected payload (HTTP 200)",
        "RedEDA response missing content blocks (HTTP 200)",
        "RedEDA response contains invalid content block (HTTP 200)",
        "RedEDA response contains invalid text block (HTTP 200)",
        "RedEDA response missing usage metadata (HTTP 200)",
        "RedEDA response missing valid token counts (HTTP 200)",
    }
)


def _is_non_neg_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _classify_error(exc: BaseException) -> str:
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        status = getattr(exc.response, "status_code", None)
        if isinstance(status, int) and not isinstance(status, bool) and 100 <= status <= 599:
            return f"http_{status}"
        return "transport_error"
    if isinstance(exc, httpx.HTTPError):
        return "transport_error"
    if isinstance(exc, RuntimeError):
        msg = str(exc)
        if msg == "RedEDA request timed out":
            return "timeout"
        if msg == "RedEDA API key is not configured":
            return "missing_api_key"
        if msg == "RedEDA request failed due to transport error":
            return "transport_error"
        if msg == "RedEDA response missing text content (HTTP 200)":
            return "missing_text_http_200"
        if msg in _HTTP_200_INVALID_MESSAGES:
            return "invalid_response_http_200"
        match = _HTTP_ERROR_RE.fullmatch(msg)
        if match:
            return f"http_{match.group(1)}"
    return "provider_error"


def _extract_answer(answer: Any) -> tuple[str, int, int] | None:
    if not isinstance(answer, dict):
        return None
    text = answer.get("text")
    input_tokens = answer.get("input_tokens")
    output_tokens = answer.get("output_tokens")
    if (
        not isinstance(text, str)
        or not _is_non_neg_int(input_tokens)
        or not _is_non_neg_int(output_tokens)
    ):
        return None
    return text, input_tokens, output_tokens


async def _call_model(
    model: Any, history: list[dict[str, str]], *, max_tokens=MAX_TOKENS, timeout=TIMEOUT_S
) -> tuple[str, int, int] | str:
    try:
        answer = await asyncio.wait_for(
            asyncio.to_thread(
                model.complete,
                [dict(m) for m in history],
                max_tokens=max_tokens,
                timeout=timeout,
            ),
            timeout=timeout + 1,
        )
    except Exception as exc:
        return _classify_error(exc)
    extracted = _extract_answer(answer)
    if extracted is None:
        return "invalid_response"
    return extracted


async def _call_mcp(client: Any, tool: str, args: dict[str, Any]) -> dict[str, Any] | None:
    try:
        response = await client.call_tool(tool, args)
        if response.isError or not response.content:
            return None
        reply = json.loads(response.content[0].text)
    except Exception:
        return None
    return reply if isinstance(reply, dict) else None


async def probe(
    model, view, *, instruction_last=False, max_tokens=MAX_TOKENS, timeout=TIMEOUT_S
) -> dict:
    """Run a two-turn in-memory MCP probe against an explicit provider."""
    manifest = dict(model.manifest())
    events: list[dict[str, Any]] = []

    def finish(passed: bool, error: str | None) -> dict[str, Any]:
        return {**manifest, "passed": passed, "events": events, "error": error}

    history: list[dict[str, str]] = [
        {"role": "user", "content": STEP1_PROMPT + "\n" + compact(view["brief"])}
    ]

    async with create_connected_server_and_client_session(server(view, True)) as client:
        step1 = await _call_model(model, history, max_tokens=max_tokens, timeout=timeout)
        if isinstance(step1, str):
            return finish(False, step1)
        text1, in1, out1 = step1
        tool1, args1 = parse_action(text1)
        if tool1 == "invalid":
            return finish(False, "invalid_action")
        if tool1 != "inspect_window" or args1 != {"area": "both"}:
            return finish(False, "unexpected_action")

        reply1 = await _call_mcp(client, tool1, args1)
        if reply1 is None:
            return finish(False, "mcp_error")
        events.append(
            {
                "tool": tool1,
                "args": dict(args1),
                "reply": reply1,
                "input_tokens": in1,
                "output_tokens": out1,
            }
        )
        if reply1 != inspect(view, "both"):
            return finish(False, "inspect_mismatch")

        maps = compact(reply1)
        second = maps + "\n" + STEP2_PROMPT if instruction_last else STEP2_PROMPT + "\n" + maps
        history.extend(
            [
                {"role": "assistant", "content": compact({"tool": tool1, **args1})},
                {"role": "user", "content": second},
            ]
        )

        step2 = await _call_model(model, history, max_tokens=max_tokens, timeout=timeout)
        if isinstance(step2, str):
            return finish(False, step2)
        text2, in2, out2 = step2
        tool2, args2 = parse_action(text2)
        if tool2 == "invalid":
            return finish(False, "invalid_action")
        if tool2 != "propose_route" or args2 != {}:
            return finish(False, "unexpected_action")

        reply2 = await _call_mcp(client, tool2, args2)
        if reply2 is None:
            return finish(False, "mcp_error")
        events.append(
            {
                "tool": tool2,
                "args": dict(args2),
                "reply": reply2,
                "input_tokens": in2,
                "output_tokens": out2,
            }
        )
        if reply2 != {"waypoints": solve(view)}:
            return finish(False, "propose_mismatch")

    return finish(True, None)
