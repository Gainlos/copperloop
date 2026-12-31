"""v0.9.3 studies. Keep the historical 20k transport check and old maps frozen."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from ..eco.runner import write
from ..rededa import RedEDA
from ..trial import kicad_version
from . import gate20, matrix, open_map
from .board import submit
from .coverage import coverage
from .isolated import dispatch
from .metrics import summarize
from .registry import prepare, registry
from .session import compact, feedback, instruction, parse_action
from .spatial import inspect

PROTOCOL = "copperloop-eval-0.9.3"


def input_hashes(views):
    return {k: sha256(compact(v).encode()).hexdigest() for k, v in views.items()}


def design(tasks, live):
    plan = gate20.design(tasks)
    plan["protocol"] = PROTOCOL
    if live:
        plan["preflight_protocol"] = gate20.PROTOCOL
    else:
        plan["models"] = []
        del plan["cohort"]
    # All three public boards have now been inspected for regression testing.
    for card in plan["tasks"].values():
        card["split"] = "development"
    for filename in ("open_map.py", "open_study.py", "matrix.py"):
        source = Path(__file__).with_name(filename).read_bytes().replace(b"\r\n", b"\n")
        plan["source"][filename] = sha256(source).hexdigest()
    return plan


def server(view, hybrid):
    mcp = FastMCP("Board window", log_level="ERROR")

    @mcp.tool()
    def inspect_window(area: Literal["reference", "blocked", "both"]) -> dict:
        """Fetch approximate maps. Test each blocked polygon's interior separately."""
        return inspect(view, area)

    if hybrid:

        @mcp.tool()
        def propose_route() -> dict:
            """Return one ungraded suggestion from the same spatial input."""
            return {"waypoints": open_map.solve(view)}

    return mcp


def control(item, brief, maps):
    if not maps:
        return "inspect_window", {"area": "both"}
    if item["arm"] == "naive":
        a, b = brief["ends"]
        pts = [] if a[0] == b[0] or a[1] == b[1] else [[b[0], a[1]]]
    else:
        pts = open_map.solve({"brief": brief, **maps})
    return "submit", {"waypoints": pts}


async def session(board, view, item, folder, model, circuits):
    """Same action and submission budgets as v0.9.2, with open obstacle semantics."""
    limits = gate20.BUDGET
    started = monotonic()
    arm, mode = item["arm"], item["regime"]
    hybrid = arm == "hybrid"
    maps = inspect(view, "both") if mode == "direct" else {}
    brief = view["brief"]
    prompt = instruction(arm, mode).replace("Maps simplified", "Reference map simplified")
    history = [dict(role="user", content=prompt + "\n" + compact({**brief, **maps}))]
    attempts, events = [], []
    status, runtime = "budget_exhausted", None
    usage = dict(input_tokens=0, output_tokens=0)
    async with create_connected_server_and_client_session(server(view, hybrid)) as client:
        for _ in range(limits["actions"]):
            if sum(usage.values()) >= limits["reported_tokens"]:
                break
            if circuits.global_reason:
                status, runtime = "runtime_error", "shared_circuit_open"
                break
            counts = dict.fromkeys(usage, 0)
            if model is None:
                tool, args = control(item, brief, maps)
            else:
                try:
                    answer = await asyncio.wait_for(
                        asyncio.to_thread(
                            model.complete,
                            history,
                            max_tokens=limits["output_per_request"],
                            timeout=limits["timeout_s"],
                        ),
                        limits["timeout_s"] + 1,
                    )
                    counts = {k: answer[k] for k in usage}
                    for key in usage:
                        usage[key] += counts[key]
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
            if status == "passed" or len(attempts) >= (limits["submissions"] if model else 1):
                break
            history.extend(
                [
                    dict(role="assistant", content=compact(dict(tool=tool, **args))),
                    dict(role="user", content=compact(reply)),
                ]
            )
    return dict(
        **item,
        status=status,
        runtime=runtime,
        attempts=attempts,
        submissions=len(attempts),
        events=events,
        **usage,
        elapsed_s=round(monotonic() - started, 3),
    )


async def execute(root, cache, plan, jobs, preflight):
    live = bool(plan["models"])
    if plan != design(list(plan["tasks"]), live) or not 1 <= jobs <= 4:
        raise ValueError("Expected a frozen open-map plan and 1 to 4 jobs")
    if root.exists() and any(p.name != "plan.json" for p in root.iterdir()):
        raise ValueError("Refusing to overwrite an existing study")
    receipt = gate20.verify(preflight, cache) if live else None
    matrix.install(root, plan)
    version = kicad_version()
    with (root / "engine.json").open("x", encoding="utf-8") as f:
        json.dump({"kicad": version}, f)
    if live:
        write(root / "admission.json", receipt)
    with TemporaryDirectory(dir=root) as tmp:
        boards = {k: prepare(k, Path(tmp) / k, cache) for k in plan["tasks"]}
        if any(b.spec != registry()[k]["spec"] for k, b in boards.items()):
            raise ValueError("Task drift")
        views = {k: open_map.public(b) for k, b in boards.items()}

        async def run_one(i, item, circuits):
            path = root / f"session-{i:04d}"
            path.mkdir()
            model = None
            if item["provider"] != "local":
                log = path / "transport.jsonl"
                model = RedEDA(item["model"], item["reasoning_effort"], audit_log=log)
                if any(item[k] != v for k, v in model.manifest().items()):
                    raise ValueError("Provider drift")
            key = item["task"]
            row = await session(boards[key], views[key], item, path, model, circuits)
            if model:
                row["transport"] = (
                    [json.loads(s) for s in log.read_bytes().splitlines()] if log.exists() else []
                )
            write(path / "result.tmp", row)
            (path / "result.tmp").replace(path / "result.json")
            print(i, key, item["model"], item["regime"], row["status"], flush=True)
            return row

        result = await dispatch(plan, receipt["admitted"] if live else [], jobs, run_one)
        data = dict(
            plan=plan,
            kicad=version,
            k=plan["k"],
            views=views,
            input_sha256=input_hashes(views),
            rows=result["rows"],
            boards={k: matrix.render_board(b, views[k]) for k, b in boards.items()},
        )
        if live:
            data.update(result, admission=receipt, coverage=coverage(plan, data["rows"]))
        else:
            data["statistics"] = summarize(data["rows"], plan["k"])
        write(root / "summary.json", data)
        return data
