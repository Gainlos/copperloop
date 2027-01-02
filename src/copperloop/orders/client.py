"""Exercise the public order API exclusively through independent MCP processes."""

import asyncio
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_TOOLS = {"resume", "brief", "scope", "station", "permit", "select_parts", "submit"}


def _need(value, code):
    if not value:
        raise ValueError(code)


def _server(db):
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "copperloop", "orders", "serve", str(db)],
        env={"PYTHONDONTWRITEBYTECODE": "1", "UV_OFFLINE": "1", "UV_NO_CONFIG": "1"},
    )


@asynccontextmanager
async def _session(db):
    async with (
        stdio_client(_server(db)) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        items = (await client.list_tools()).tools
        _need(len(items) == len(_TOOLS) and {t.name for t in items} == _TOOLS, "tool_boundary")
        yield client


async def _call(client, name, args):
    result = await client.call_tool(name, args)
    _need(not result.isError and type(result.structuredContent) is dict, "bad_reply")
    return result.structuredContent


def _cursor(state):
    token = state.get("cursor")
    _need(type(token) is str and re.fullmatch("[a-f0-9]{32}", token), "cursor")
    return token


async def _resume(client):
    state = await _call(client, "resume", {})
    _cursor(state)
    _need(
        "epoch" in state
        and type(state.get("phase")) is str
        and type(state.get("receipts")) is dict
        and type(state.get("parts")) is dict
        and type(state.get("spent")) is int
        and state["spent"] >= 0,
        "resume",
    )
    return state


def _answer(state, name):
    row = state["receipts"].get(name)
    _need(type(row) is dict and "revision" in row and type(row.get("answer")) is str, "receipt")
    return row["answer"]


async def _drill(db):
    async with _session(db) as first, _session(db) as second:
        clients = first, second
        start, other = await asyncio.gather(*(_resume(client) for client in clients))
        _need(
            start["cursor"] == other["cursor"]
            and start["epoch"] == other["epoch"]
            and all(
                not s["receipts"] and not s["parts"] and s["spent"] == 0 for s in (start, other)
            ),
            "initial_state",
        )
        requests = [dict(request=f"race-{i}", cursor=start["cursor"]) for i in range(2)]
        replies = await asyncio.gather(
            *(_call(client, "scope", req) for client, req in zip(clients, requests, strict=True))
        )
        statuses = [r.get("status") for r in replies]
        _need(statuses.count("ok") == statuses.count("conflict") == 1, "race")
        i = statuses.index("ok")
        original, accepted = requests[i], replies[i]
        _need(_cursor(accepted) != start["cursor"], "cursor_advance")
        _need(await _call(clients[i], "scope", original) == accepted, "immediate_replay")

    # The previous two servers have exited. Before any other tool, resend exactly
    # the same operation, including the cursor from before its first commit.
    async with _session(db) as restarted:
        _need(await _call(restarted, "scope", original) == accepted, "restart_replay")
        station = await _call(
            restarted, "station", dict(request="race-station", cursor=accepted["cursor"])
        )
        _need(station.get("status") == "ok", "station")
        recorded = await _call(restarted, "scope", original)
        _need(recorded.get("status") == "recorded", "superseded")
        collision = await _call(restarted, "permit", original | {"cursor": _cursor(station)})
        _need(collision.get("status") == "collision", "collision")
        denied = await restarted.call_tool("approve", {})
        _need(denied.isError and denied.structuredContent is None, "host_only")
        final = await _resume(restarted)
        _need(
            final["cursor"] == _cursor(station) != accepted["cursor"]
            and final["epoch"] == start["epoch"]
            and final["phase"] == start["phase"]
            and final["spent"] == 2
            and set(final["receipts"]) == {"scope", "station"}
            and _answer(final, "scope") == "single"
            and _answer(final, "station") == "left"
            and not final["parts"],
            "final_state",
        )
        return dict(
            processes=3,
            contenders=2,
            conflicts=statuses.count("conflict"),
            exact_replays=2,
            recorded=True,
            collision=True,
            host_only=True,
            spent=final["spent"],
            receipts=len(final["receipts"]),
            permit=False,
        )


def _next(state):
    """Choose a single next operation from public receipts, never a scenario ID."""
    if "scope" not in state["receipts"]:
        return "scope", {}
    scope = _answer(state, "scope")
    if scope == "single":
        if "station" not in state["receipts"]:
            return "station", {}
        action = _answer(state, "station")
        _need(action in ("left", "eco"), "station")
        targets = (action,)
    else:
        _need(scope == "both", "scope")
        if "permit" not in state["receipts"]:
            return "permit", {}
        permit = _answer(state, "permit")
        _need(permit in ("allow", "deny"), "permission")
        action = "split" if permit == "allow" else "review"
        targets = ("common", "left", "eco") if action == "split" else ("common",)
    for target in targets:
        if target not in state["parts"]:
            return "select_parts", {"target": target}
        row = state["parts"][target]
        expected = "review" if target == "common" else "proposed"
        _need(type(row) is dict and row.get("status") == expected, "selection_evidence")
    return "submit", {"action": action}


async def _propose(db):
    async with _session(db) as client:
        await _call(client, "brief", {})
        state = await _resume(client)
        for writes in range(1, 11):
            _need(state["phase"] not in ("draft", "review", "withdrawn", "cancelled"), "closed")
            name, extra = _next(state)
            cursor = state["cursor"]
            # Deterministic request ID for the single operation chosen at this cursor.
            args = {"request": "plan." + cursor, "cursor": cursor, **extra}
            response = await _call(client, name, args)
            if response.get("status") == "conflict":
                state = await _resume(client)
                continue
            _need(response.get("status") == "ok", "operation_failed")
            state = await _resume(client)
            _need(state["cursor"] == _cursor(response) != cursor, "concurrent_change")
            if name == "submit":
                action = extra["action"]
                phase = "review" if action == "review" else "draft"
                _need(state["phase"] == phase, "submission_state")
                return dict(
                    status="ok", phase=phase, action=action, writes=writes, spent=state["spent"]
                )
        raise ValueError("operation_limit")


def drill(db: Path) -> dict:
    """Race two stdio clients on a fresh single-left order and restart a third."""
    return asyncio.run(asyncio.wait_for(_drill(db), timeout=60))


def propose(db: Path) -> dict:
    """Continue an open order in at most ten writes. Never approve or export."""
    return asyncio.run(asyncio.wait_for(_propose(db), timeout=60))
