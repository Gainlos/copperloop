"""Scripted controls run across a real MCP client/server boundary. No model calls."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import AnyUrl

from ..functional.grade import engines, write_json
from ..receivers.grade import baseline
from ..receivers.solver import solve
from ..receivers.spec import BOARDS
from . import policy
from .session import URI, Session, inspect, server, verifier
from .view import MAX_ACTIONS, MAX_SUBMISSIONS, MODES, POLICIES, PROTOCOL


def plan():
    return dict(
        protocol=PROTOCOL,
        projects={k: b.source["digest"] for k, b in BOARDS.items()},
        max_actions=MAX_ACTIONS,
        max_submissions=MAX_SUBMISSIONS,
        model_runs=0,
        trials=[
            dict(case=key, view=mode, policy=arm)
            for key in BOARDS
            for mode in MODES
            for arm in POLICIES
        ],
    )


async def episode(view, out, verify, arm, *, known_answer=None):
    s = Session(view, out, verify, policy=arm)
    try:
        async with create_connected_server_and_client_session(server(s)) as client:
            order = json.loads((await client.read_resource(AnyUrl(URI))).contents[0].text)

            async def call(name, args):
                result = await client.call_tool(name, args)
                if result.isError:
                    raise RuntimeError("MCP action failed")
                return json.loads(result.content[0].text)

            await policy.run(arm, order, call, replay=known_answer)
    except Exception as exc:
        # AnyIO propagates failures through exception groups. Preserve the infrastructure
        # outcome without serializing provider data or local paths.
        s.state = "runtime_error"
        errors = getattr(exc, "exceptions", (exc,))
        write_json(out / "runtime.json", dict(types=[type(x).__name__ for x in errors]))
    return s.finish()


def run(root, out, workers):
    if any(out.resolve().is_relative_to((root / b.family).resolve()) for b in BOARDS.values()):
        raise ValueError("Choose an output directory outside the pinned sources")
    versions = engines()
    study = plan()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", dict(**study, engines=versions))

    def project(bench):
        records = []
        try:
            control = baseline(bench, root)
            verify = verifier(bench, root, versions, control)
            for mode in MODES:
                view = inspect(bench, root, mode)
                for arm in POLICIES:
                    known = solve(bench, "joint") if arm == "replay" else None
                    path = out / bench.key / mode / arm
                    row = asyncio.run(episode(view, path, verify, arm, known_answer=known))
                    records.append(row)
                    print(
                        bench.key,
                        mode,
                        arm,
                        row["status"],
                        row["actions"],
                        row["submissions"],
                        flush=True,
                    )
        except (OSError, RuntimeError, ValueError, IndexError, KeyError, TypeError) as exc:
            folder = out / bench.key
            folder.mkdir(parents=True, exist_ok=True)
            write_json(folder / "runtime.json", dict(reason=type(exc).__name__))
        return records

    with ThreadPoolExecutor(max_workers=workers) as pool:
        sessions = [r for batch in pool.map(project, BOARDS.values()) for r in batch]
    write_json(out / "sessions.json", sessions)
    incomplete = len(sessions) != len(study["trials"])
    return (
        2 if incomplete or any(s["status"] in ("runtime_error", "timeout") for s in sessions) else 0
    )
