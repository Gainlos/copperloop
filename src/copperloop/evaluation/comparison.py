"""Paired input study with one model queue per admitted model and fresh KiCad trials."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from mcp.shared.memory import create_connected_server_and_client_session

from ..eco.runner import write
from ..rededa import RedEDA
from ..trial import kicad_version
from . import gate20, inputs, matrix, open_map, open_study, pairs, spatial
from .board import submit
from .isolated import dispatch
from .registry import prepare, registry
from .session import compact, feedback

PROTOCOL = "copperloop-eval-1.0.0"


def design(tasks, live, *, hybrid=False):
    plan = open_study.design(tasks, live)
    plan.update(
        protocol=PROTOCOL,
        regimes=list(pairs.REGIMES),
        controls=["naive", "solver", "grid"],
        control_submissions=1,
        arms=["agent", "hybrid"] if hybrid else ["agent"],
    )
    for name in (
        "region.py",
        "grid_search.py",
        "inputs.py",
        "pairs.py",
        "comparison.py",
        "registry.py",
        "tasks.json",
        "../return_path/geometry.py",
    ):
        raw = (Path(__file__).parent / name).read_bytes().replace(b"\r\n", b"\n")
        plan["source"][name] = sha256(raw).hexdigest()
    return plan


def maps(board):
    return {"legacy": spatial.public(board), "open": open_map.public(board)}


def select(views, item):
    return views[item["task"]]["legacy" if item["regime"] == "legacy" else "open"]


async def session(board, view, item, folder, model, circuits):
    limits = gate20.BUDGET
    started = monotonic()
    arm, mode = item["arm"], item["regime"]
    window = inputs.Window(view, mode, arm == "hybrid")
    history = [dict(role="user", content=inputs.message(view, mode, window.hybrid))]
    attempts, events = [], []
    status, runtime = "budget_exhausted", None
    usage = dict(input_tokens=0, output_tokens=0)
    async with create_connected_server_and_client_session(window.server()) as client:
        for _ in range(limits["actions"]):
            if sum(usage.values()) >= limits["reported_tokens"]:
                break
            if circuits.global_reason:
                status, runtime = "runtime_error", "shared_circuit_open"
                break
            counts = dict.fromkeys(usage, 0)
            if model is None:
                tool, args = inputs.control(arm, mode, view["brief"], window.latest)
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
                    tool, args = inputs.parse(answer["text"])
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
            elif window.allows(tool, args):
                response = await client.call_tool(tool, args)
                if response.isError:
                    raise ValueError("MCP map request failed")
                reply = json.loads(response.content[0].text)
            else:
                reply = inputs.BAD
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
        map_chars=window.map_chars,
        elapsed_s=round(monotonic() - started, 3),
    )


def usage(logs):
    """Include reported tokens on failures without a parsed action, e.g. max_tokens."""
    return {
        key: sum(log["reported"][i] for log in logs if log["reported"])
        for i, key in enumerate(("input_tokens", "output_tokens"))
    }


async def execute(root, cache, plan, jobs, preflight):
    live = bool(plan["models"])
    if (
        plan != design(list(plan["tasks"]), live, hybrid="hybrid" in plan["arms"])
        or not 1 <= jobs <= 4
    ):
        raise ValueError("Expected a frozen input comparison and 1 to 4 jobs")
    if root.exists() and any(p.name != "plan.json" for p in root.iterdir()):
        raise ValueError("Use a fresh comparison directory")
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
        views = {k: maps(b) for k, b in boards.items()}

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
            row = await session(boards[key], select(views, item), item, path, model, circuits)
            if model:
                logs = (
                    [json.loads(s) for s in log.read_bytes().splitlines()] if log.exists() else []
                )
                row.update(transport=logs, **usage(logs))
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
            input_sha256=open_study.input_hashes(views),
            **result,
            boards={k: matrix.render_board(b, views[k]["open"]) for k, b in boards.items()},
            coverage=pairs.summarize(plan, result["rows"]),
        )
        if live:
            data["admission"] = receipt
        write(root / "summary.json", data)
        return data
