"""Single-use MCP context, bounded request transcript and fresh KiCad submissions."""

import asyncio
import json
from time import monotonic

from mcp.shared.memory import create_connected_server_and_client_session

from .board import Route, submit
from .spatial import inspect, server, solve

LIMITS = dict(
    submissions=2, actions=4, output_per_request=1900, reported_tokens=24000, timeout_s=100
)
INSTRUCTION = """Repair the one F.Cu trace. Minimize its unsupported length outside the two pads.
Keep all else fixed. JSON only. Every message must contain one action, no explanations.
Units mm. Coordinates absolute, y down. Windows [left,top,right,bottom]. Each polygon
is [exterior,hole,...] of XY rings. Reference is connected ground on B.Cu. Blocked
is an approximate forbidden F.Cu CENTERLINE region already enlarged for clearance.
Use horizontal, vertical or 45-degree segments only. Do not cross yourself. No vias.
Keep total trace length and sum of unsupported spans outside pads within both limits.
Initial route fails. Maps simplified to 0.025 mm. KiCad and the exact geometry decide.
Actions: {"tool":"inspect_window","area":"both"} (or "reference", "blocked") for maps;
{"tool":"submit","waypoints":[[x,y],...]} for 0-10 intermediate points BETWEEN ends
(do NOT repeat ends). You have four actions including at most two submissions.
After failure use the measurements to revise. No other actions."""


def instruction(arm, regime):
    prompt = INSTRUCTION
    if arm == "hybrid":
        prompt += ' Also allowed after obtaining maps: {"tool":"propose_route"} gives one ungraded suggestion. Submit your own final decision.'
    if regime == "mcp":
        prompt += " Use inspect_window to obtain maps yourself. A suggestion requires both maps."
    return prompt


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def parse_action(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.removeprefix("```").removesuffix("```").removeprefix("json").strip()
    try:
        action = json.loads(text)
    except (ValueError, RecursionError):
        return "invalid", {}
    if isinstance(action, dict):
        tool = action.pop("tool", None)
        if (
            tool == "inspect_window"
            and set(action) == {"area"}
            and action["area"] in ("blocked", "reference", "both")
        ):
            return tool, action
        if tool == "propose_route" and not action:
            return tool, {}
        if tool == "submit" and set(action) == {"waypoints"}:
            try:
                r = Route.model_validate(action)
                if all(len(p) == 2 and max(map(abs, p)) < 1e4 for p in r.waypoints):
                    return tool, r.model_dump()
            except ValueError:
                pass
    return "invalid", {}


def feedback(attempt):
    return dict(
        outcome=attempt["outcome"],
        metrics=attempt.get("metrics"),
        failed=[k for k, v in attempt.get("checks", {}).items() if not v],
    )


async def session(board, view, schedule, folder, model=None):
    arm = schedule["arm"]
    regime = schedule["regime"]
    hybrid = arm == "hybrid"
    live = arm in ("agent", "hybrid")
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
        for _ in range(LIMITS["actions"]):
            counts = dict(input_tokens=0, output_tokens=0)
            if live:
                if sum(usage.values()) >= LIMITS["reported_tokens"]:
                    break
                try:
                    answer = await asyncio.wait_for(
                        asyncio.to_thread(
                            model.complete,
                            history,
                            max_tokens=LIMITS["output_per_request"],
                            timeout=LIMITS["timeout_s"],
                        ),
                        timeout=LIMITS["timeout_s"] + 1,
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
            elif not maps:
                tool, args = "inspect_window", dict(area="both")
            else:
                a, b = view["brief"]["ends"]
                naive = [] if a[0] == b[0] or a[1] == b[1] else [[b[0], a[1]]]
                tool, args = (
                    "submit",
                    dict(
                        waypoints=naive
                        if arm == "naive"
                        else solve(dict(brief=view["brief"], **maps))
                    ),
                )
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
            if (
                status == "passed"
                or len(attempts) >= LIMITS["submissions"]
                or (not live and attempts)
            ):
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
