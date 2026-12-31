"""Bounded v0.9.2 live loop. Preserve the hashed legacy session and action grammar."""

import asyncio
import json
from time import monotonic

from mcp.shared.memory import create_connected_server_and_client_session

from .board import submit
from .gate20 import BUDGET
from .session import compact, feedback, instruction, parse_action
from .spatial import inspect, server


async def live_session(board, view, schedule, folder, model, circuits):
    arm = schedule["arm"]
    regime = schedule["regime"]
    hybrid = arm == "hybrid"
    started = monotonic()
    attempts = []
    events = []
    status = "budget_exhausted"
    usage = {"input_tokens": 0, "output_tokens": 0}
    runtime = None
    maps = inspect(view, "both") if regime == "direct" else {}
    history = [
        dict(
            role="user",
            content=instruction(arm, regime) + "\n" + compact(dict(**view["brief"], **maps)),
        )
    ]
    async with create_connected_server_and_client_session(server(view, hybrid)) as client:
        for _ in range(BUDGET["actions"]):
            counts = dict(input_tokens=0, output_tokens=0)
            if sum(usage.values()) >= BUDGET["reported_tokens"]:
                break
            if circuits.global_reason:
                runtime = "shared_circuit_open"
                status = "runtime_error"
                break
            try:
                answer = await asyncio.wait_for(
                    asyncio.to_thread(
                        model.complete,
                        history,
                        max_tokens=BUDGET["output_per_request"],
                        timeout=BUDGET["timeout_s"],
                    ),
                    timeout=BUDGET["timeout_s"] + 1,
                )
                counts = {k: answer[k] for k in usage}
                for k in usage:
                    usage[k] += counts[k]
                tool, args = parse_action(answer["text"])
            except (RuntimeError, TimeoutError, ValueError, KeyError, TypeError) as exc:
                status = "runtime_error"
                runtime = type(exc).__name__
                if type(exc) is RuntimeError and str(exc).startswith("RedEDA "):
                    runtime = str(exc)[:100]
                break
            if tool == "submit":
                trial = await asyncio.to_thread(
                    submit, board, args["waypoints"], folder / f"{len(attempts) + 1:02d}"
                )
                attempts.append(trial)
                reply = feedback(trial)
                if trial["passed"]:
                    status = "passed"
            elif tool == "inspect_window" or (
                tool == "propose_route" and hybrid and len(maps) == 2
            ):
                response = await client.call_tool(tool, args)
                if response.isError:
                    raise ValueError("MCP spatial query failed")
                reply = json.loads(response.content[0].text)
                if tool == "inspect_window":
                    maps.update(reply)
            else:
                reply = {
                    "error": "Use an allowed action. Inspect both maps before requesting a suggestion."
                }
            events.append(dict(tool=tool, args=args, reply=reply, **counts))
            if status == "passed" or len(attempts) >= BUDGET["submissions"]:
                break
            history.extend(
                [
                    dict(role="assistant", content=compact(dict(tool=tool, **args))),
                    dict(role="user", content=compact(reply)),
                ]
            )
    return dict(
        **schedule,
        status=status,
        runtime=runtime,
        attempts=attempts,
        submissions=len(attempts),
        events=events,
        **usage,
        elapsed_s=round(monotonic() - started, 3),
    )
