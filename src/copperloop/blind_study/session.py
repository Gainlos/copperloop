"""Bounded Anthropic Messages transport and independent public-tool loop."""

import asyncio
import time

import httpx
from pydantic import ValidationError

from ..blind import baselines, kit
from ..blind.participant import Design, preview
from ..blind.workorder import canonical, digest
from ..functional.fixture import InvalidArtifact
from ..rededa import ANTHROPIC_VERSION, MESSAGES_URL, RedEDA
from .protocol import BUDGET, PROBE, PROBE_SYSTEM, SYSTEM, tools


def public_prompt(task, probe):
    if probe:
        return canonical(baselines.choose(task, "fixed")).decode()
    files = kit.bundle(task)
    return files["instruction.md"].decode() + "\n" + files["requirements.json"].decode()


async def send(cfg, payload, timeout):
    key = RedEDA(cfg["model"], cfg["reasoning_effort"])._resolve_api_key()
    async with httpx.AsyncClient(
        transport=httpx.AsyncHTTPTransport(retries=0),
        trust_env=False,
        follow_redirects=False,
        timeout=timeout,
    ) as client:
        response = await client.post(
            MESSAGES_URL,
            headers={"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION},
            json=payload,
        )
    if response.status_code != 200:
        # Public diagnostics are limited to known field names. Discard body and headers.
        hints = (
            "tool_choice",
            "parallel",
            "thinking",
            "schema",
            "max_tokens",
            "invalid_request",
            "unsupported",
            "effort",
            "model",
            "not support",
            "tool_use",
            "tools",
        )
        msg = response.text.lower()
        return response.status_code, {"hints": [k for k in hints if k in msg]}
    return 200, response.json()


def token_pair(body):
    usage = body.get("usage")
    if isinstance(usage, dict):
        pair = [usage.get(k) for k in ("input_tokens", "output_tokens")]
        if all(type(n) is int and n >= 0 for n in pair):
            return pair
    return None


async def play(task, cfg, out, *, probe=False, request=send):
    """Retain validated CAD and allowlisted telemetry only. No model text or hidden blocks."""
    budget = PROBE if probe else BUDGET
    messages = [dict(role="user", content=public_prompt(task, probe))]
    trace = []
    started = time.monotonic()
    totals = [0, 0]
    previews = 0
    private = []

    def finish(status, reason=None):
        measured = bool(trace) and all(t.get("tokens") is not None for t in trace)
        return dict(
            status=status,
            reason=reason,
            events=trace,
            previews=previews,
            elapsed_s=round(time.monotonic() - started, 3),
            input_tokens=totals[0] if measured else None,
            output_tokens=totals[1] if measured else None,
        )

    for number in range(budget["requests"]):
        remaining = budget["seconds"] - (time.monotonic() - started)
        allowance = min(
            budget["output_tokens"] - totals[1], budget["reported_token_guard"] - sum(totals)
        )
        if remaining <= 0 or allowance <= 0:
            return finish("budget_exhausted", "time_or_tokens")
        params = dict(
            model=cfg["model"],
            system=PROBE_SYSTEM if probe else SYSTEM,
            messages=messages,
            max_tokens=allowance,
            tools=tools(),
            tool_choice={"type": "auto"},
        )
        item = dict(http=None, stop=None, tokens=None, action=None, limit=allowance)
        trace.append(item)
        try:
            async with asyncio.timeout(remaining):
                code, body = await request(cfg, params, remaining)
        except (TimeoutError, httpx.TimeoutException):
            return finish("budget_exhausted", "timeout")
        except (ValueError, httpx.HTTPError, RuntimeError, OSError):
            return finish("runtime_error", "transport")
        item["http"] = code
        if code != 200 or not isinstance(body, dict):
            if isinstance(body, dict) and probe:
                item["hints"] = body.get("hints", [])
            return finish("runtime_error", "http")
        item["tokens"] = token_pair(body)
        stop = body.get("stop_reason")
        item["stop"] = (
            stop
            if stop in ("tool_use", "max_tokens", "end_turn", "refusal", "stop_sequence")
            else "other"
        )
        if not item["tokens"]:
            return finish("runtime_error", "usage_missing")
        totals = [a + b for a, b in zip(totals, item["tokens"], strict=True)]
        if stop == "max_tokens" or item["tokens"][1] > allowance:
            return finish("budget_exhausted", "output_cap")
        content = body.get("content")
        if not isinstance(content, list):
            return finish("runtime_error", "malformed_response")
        calls = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
        if len(calls) != 1:
            return finish("invalid_submission", "tool_count")
        call = calls[0]
        action = call.get("name")
        if (
            action not in ("preview_design", "submit_design")
            or not isinstance(call.get("id"), str)
            or not call["id"]
        ):
            return finish("invalid_submission", "unauthorized_tool")
        item["action"] = action
        try:
            proposal = Design.model_validate(call.get("input")).model_dump()
        except ValidationError:
            return finish("invalid_submission", "invalid_schema")
        if probe and (
            action != ("preview_design", "submit_design")[number]
            or proposal != baselines.choose(task, "fixed")
        ):
            return finish("invalid_submission", "probe_mismatch")
        raw = canonical(proposal)
        item["design_sha256"] = digest(raw)
        private.append(dict(action=action, design=proposal))
        if action == "submit_design":
            try:
                files = kit.artifacts(task["id"], raw)
            except InvalidArtifact:
                return finish("invalid_submission", "design_contract")
            kit.write(out / "delivery", files)
            return finish("delivered")
        if previews >= budget["previews"]:
            return finish("budget_exhausted", "preview_limit")
        previews += 1
        result = preview(task, proposal)
        private[-1]["result"] = result
        item["feedback_sha256"] = digest(canonical(result))
        (out / f"preview-{previews}.json").write_bytes(canonical(private[-1]))
        messages.extend(
            [
                dict(role="assistant", content=content),
                dict(
                    role="user",
                    content=[
                        dict(
                            type="tool_result",
                            tool_use_id=call["id"],
                            content=canonical(result).decode(),
                        )
                    ],
                ),
            ]
        )
    return finish("budget_exhausted", "request_limit")
