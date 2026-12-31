"""Serial sessions within each model, independent lanes across admitted models."""

import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..eco.runner import write
from ..rededa import RedEDA
from ..trial import kicad_version
from . import gate20, matrix
from .circuits import Circuits
from .registry import prepare, registry
from .session import session
from .spatial import public
from .turns import live_session


async def dispatch(plan, admitted, jobs, run_one):
    items = list(enumerate(matrix.schedule(plan), 1))
    slots = asyncio.Semaphore(jobs)
    circuits = Circuits()
    rows = {}
    journal = []

    async def lane(model):
        for i, item in items:
            if item["model"] != model:
                continue
            async with slots:
                if circuits.blocked(model):
                    return
                journal.append(i)
                row = await run_one(i, item, circuits)
                rows[i] = row
                journal.append(-i)
                reason = circuits.observe(row)
                if reason:
                    print(model, "halted", reason, flush=True)
                    return

    for control in plan["controls"]:
        await lane(control)
    await asyncio.gather(*(lane(m) for m in admitted))
    return dict(
        rows=[rows[i] for i in sorted(rows)],
        journal=journal,
        stopped=circuits.stopped,
        global_reason=circuits.global_reason,
    )


async def execute(root, cache, plan, jobs, preflight):
    if not 1 <= jobs <= 4 or plan != gate20.design(list(plan["tasks"])):
        raise ValueError("Expected a frozen 20k plan with 1 to 4 jobs")
    if root.exists() and any(p.name != "plan.json" for p in root.iterdir()):
        raise ValueError("Refusing to repeat a started study")
    receipt = gate20.verify(preflight, cache)
    matrix.install(root, plan)
    version = kicad_version()
    # Exclusive claim prevents a second operator from starting the same study.
    with (root / "engine.json").open("x", encoding="utf-8") as engine:
        json.dump({"kicad": version}, engine)
    write(root / "admission.json", receipt)
    with TemporaryDirectory(dir=root) as tmp:
        boards = {k: prepare(k, Path(tmp) / k, cache) for k in plan["tasks"]}
        if any(b.spec != registry()[k]["spec"] for k, b in boards.items()):
            raise ValueError("Task drift")
        views = {k: public(b) for k, b in boards.items()}

        async def run_one(i, item, circuits):
            path = root / f"session-{i:04d}"
            path.mkdir()
            key = item["task"]
            if item["provider"] == "local":
                row = await session(boards[key], views[key], item, path)
            else:
                log = path / "transport.jsonl"
                client = RedEDA(item["model"], item["reasoning_effort"], audit_log=log)
                if any(item[k] != v for k, v in client.manifest().items()):
                    raise ValueError("Provider settings changed")
                row = await live_session(boards[key], views[key], item, path, client, circuits)
                row["transport"] = (
                    [json.loads(s) for s in log.read_bytes().splitlines()] if log.exists() else []
                )
            write(path / "result.tmp", row)
            (path / "result.tmp").replace(path / "result.json")
            print(
                i,
                key,
                item["model"],
                item["arm"],
                item["regime"],
                row["status"],
                row["runtime"] or "",
                flush=True,
            )
            return row

        result = await dispatch(plan, receipt["admitted"], jobs, run_one)
        data = dict(
            plan=plan,
            kicad=version,
            k=plan["k"],
            admission=receipt,
            boards={k: matrix.render_board(b, views[k]) for k, b in boards.items()},
            views=views,
            **result,
        )
        write(root / "observations.json", data)
        from .coverage import coverage

        data["coverage"] = coverage(plan, data["rows"])
        write(root / "summary.json", data)
        return data


def main(args, tasks):
    if not args.live or getattr(args, "calibrated", False):
        raise ValueError("--profile 20k requires --live and replaces --calibrated")
    if args.action == "preflight":
        return 0 if asyncio.run(gate20.preflight(args.out, args.cache)) else 1
    plan = gate20.design(tasks)
    if args.action == "plan":
        matrix.install(args.out, plan)
        print(len(list(matrix.schedule(plan))), "scheduled sessions")
        return 0
    if args.resume or args.limit is not None:
        raise ValueError("The 20k study requires a fresh run without --limit or --resume")
    data = asyncio.run(execute(args.out, args.cache, plan, args.jobs, args.preflight))
    counts = data["coverage"]["overview"]
    print(counts["observed"], "observed,", counts["remaining"], "unrun")
    return 0 if counts["complete"] else 1
