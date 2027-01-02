"""Same tool loop as v1.1.1, with a session-local cap and journaled requests."""

import asyncio
import time

import httpx
from pydantic import ValidationError

from ..blind import kit
from ..blind.participant import Design, preview
from ..blind.workorder import canonical, digest
from ..blind_study.protocol import SYSTEM, tools
from ..blind_study.session import public_prompt, send, token_pair
from ..functional.fixture import InvalidArtifact
from .probe import CAPS

LIMITS = dict(requests=5, previews=4, submissions=1, seconds=1200, reported_token_guard=250000)


async def play(task, cfg, out, cap, *, request=send):
    if cap not in CAPS:
        raise ValueError("unknown_cap")
    budget = dict(**LIMITS, output_tokens=cap)
    messages = [dict(role="user", content=public_prompt(task, False))]
    trace = []
    started = time.monotonic()
    totals = [0, 0]
    previews = 0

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
            system=SYSTEM,
            messages=messages,
            max_tokens=allowance,
            tools=tools(),
            tool_choice={"type": "auto"},
        )
        item = dict(http=None, stop=None, tokens=None, action=None, limit=allowance)
        trace.append(item)
        # On interruption record the in-flight request as missing usage rather than retrying.
        with (out / f"request-{number}.json").open("xb") as f:
            f.write(canonical(finish("runtime_error", "interrupted")))
        try:
            async with asyncio.timeout(remaining):
                code, body = await request(cfg, params, remaining)
        except (TimeoutError, httpx.TimeoutException):
            return finish("budget_exhausted", "timeout")
        except (ValueError, httpx.HTTPError, RuntimeError, OSError):
            return finish("runtime_error", "transport")
        item["http"] = code
        if code != 200 or not isinstance(body, dict):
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
        raw = canonical(proposal)
        item["design_sha256"] = digest(raw)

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
        data = dict(action=action, design=proposal, result=result)
        item["feedback_sha256"] = digest(canonical(result))
        (out / f"preview-{previews}.json").write_bytes(canonical(data))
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
