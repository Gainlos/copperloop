"""Predeclared independent sessions. Shards never infer a run from a partial board."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path

from ..eco.runner import write
from ..rededa import RedEDA, catalog
from ..trial import kicad_version
from .metrics import summarize
from .probe import MAX_TOKENS
from .registry import prepare, registry
from .session import LIMITS, compact, session
from .spatial import public

CORE4 = (
    "deepseek-flash",
    "qwen4-max",
    "glm-5.4",
    "MiniMax/MiniMax-M4",
)
MODELS = (*CORE4, "RedAtlas1.2-27B-Instruct")
PROTOCOL = "copperloop-eval-0.9.0"
CALIBRATED_PROTOCOL = "copperloop-eval-0.9.1"


def configs():
    return [
        RedEDA(model, "max" if i == 0 else "medium").manifest() for i, model in enumerate(MODELS)
    ]


def check_catalog(plan):
    """Use the local web profile for live admission only, never for archive replay."""
    available = catalog()
    if not all(m["model"] in available for m in plan["models"]):
        raise ValueError("Missing preflight model in configured web profile")


def calibrated(tasks, *, cohort=None):
    from . import calibration

    if cohort not in (None, "core4"):
        raise ValueError("Unknown model cohort")
    plan = design(tasks, False)
    if cohort:
        plan["cohort"] = cohort
    return {
        **plan,
        "protocol": CALIBRATED_PROTOCOL,
        "models": calibration.configs(CORE4) if cohort else calibration.configs(),
        "limits": {**plan["limits"], "output_per_request": MAX_TOKENS},
    }


def design(tasks, live):
    identifiers = registry()
    sources = {
        n: sha256(Path(__file__).with_name(n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for n in ("spatial.py", "board.py", "session.py", "metrics.py")
    }
    cards = {}
    for key in tasks:
        r = identifiers[key]
        cards[key] = dict(
            project=r["spec"]["project"],
            split=r["spec"]["split"],
            task_sha256=sha256(compact(r).encode()).hexdigest(),
        )
    if not cards or len(cards) != len(tasks):
        raise ValueError("Select unique tasks")
    return dict(
        protocol=PROTOCOL,
        tasks=cards,
        k=3,
        models=configs() if live else [],
        limits=LIMITS,
        source=sources,
        regimes=["direct", "mcp"],
        controls=["naive", "solver"],
        arms=["agent", "hybrid"],
    )


def schedule(plan):
    for task, card in plan["tasks"].items():
        base = dict(task=task, project=card["project"], split=card["split"])
        for policy in plan["controls"]:
            for regime in plan["regimes"]:
                yield dict(
                    **base,
                    arm=policy,
                    regime=regime,
                    provider="local",
                    model=policy,
                    api_protocol="local",
                    reasoning_effort="none",
                    repeat=1,
                )
    for repeat in range(1, plan["k"] + 1):
        for j, arm in enumerate(plan["arms"]):
            for task, card in plan["tasks"].items():
                for i, model in enumerate(plan["models"]):
                    for regime in plan["regimes"][:: 1 if (i + j + repeat) % 2 else -1]:
                        yield dict(
                            task=task,
                            project=card["project"],
                            split=card["split"],
                            arm=arm,
                            regime=regime,
                            **model,
                            repeat=repeat,
                        )


def install(root, plan):
    root.mkdir(exist_ok=True, parents=True)
    f = root / "plan.json"
    if f.exists():
        if json.loads(f.read_bytes()) != plan:
            raise ValueError("Different frozen experiment")
    else:
        write(f, plan)


def render_board(b, view):
    return dict(
        window=b.spec["window"],
        signal=b.spec["signal"],
        reference=view["reference"],
        pads=view["brief"]["pads"],
        start=view["brief"]["start"],
        gap_limit_mm=b.spec["gap_limit_mm"],
    )


async def execute(root, cache, plan, jobs, *, resume=False, limit=None, preflight=None):
    tasks = list(plan["tasks"])
    live = bool(plan["models"])
    is_calibrated = live and plan.get("protocol") == CALIBRATED_PROTOCOL
    if is_calibrated:
        if plan != calibrated(tasks, cohort=plan.get("cohort")):
            raise ValueError("Incorrect or stale plan")
    elif plan != design(tasks, live):
        raise ValueError("Incorrect or stale plan")
    if not (1 <= jobs <= 8):
        raise ValueError("Expected 1 to 8 jobs")
    items = list(schedule(plan))
    if limit is not None and not 1 <= limit <= len(items):
        raise ValueError("Invalid scheduled session limit")
    # Never let other workers spend requests before detecting an interrupted shard.
    if root.exists() and not (root / "plan.json").exists() and any(root.iterdir()):
        raise ValueError("A nonempty run needs its original plan")
    plan_file = root / "plan.json"
    if plan_file.exists() and json.loads(plan_file.read_bytes()) != plan:
        raise ValueError("Different frozen experiment")
    prior_rows = {}
    for i, item in enumerate(items, 1):
        path = root / f"session-{i:04d}"
        if path.exists():
            file = path / "result.json"
            if not (resume and file.is_file()):
                raise ValueError(f"{path.name} already exists or is incomplete")
            prior = json.loads(file.read_bytes())
            if any(prior.get(k) != v for k, v in item.items()):
                raise ValueError("Different scheduled run")
            prior_rows[i] = prior
    if live:
        if not is_calibrated:
            raise ValueError("Legacy live protocol cannot be executed; use calibrated protocol")
        if preflight is None:
            raise ValueError("Live run requires verified preflight")
        from . import calibration
        from .breaker import Breaker

        breaker_file = root / "breaker.json"
        if breaker_file.exists():
            raise ValueError("Run halted by circuit breaker")
        if list(prior_rows) != list(range(1, len(prior_rows) + 1)):
            raise ValueError("Incomplete live session history. Cannot safely resume")
        breaker = Breaker()
        for i, prior in prior_rows.items():
            reason = breaker.observe(prior)
            if reason:
                install(root, plan)
                write(breaker_file, {"reason": reason, "session": i})
                raise ValueError(f"Circuit breaker tripped at session {i}: {reason}")
        if "cohort" in plan:
            calibration.verify(Path(preflight), cache, cohort=plan["cohort"])
        else:
            calibration.verify(Path(preflight), cache)
    install(root, plan)
    version = kicad_version()
    engine = root / "engine.json"
    if engine.exists() and json.loads(engine.read_bytes()) != {"kicad": version}:
        raise ValueError("KiCad version drift on resume")
    if not engine.exists():
        write(engine, {"kicad": version})
    # Prepare from trusted inputs even on resume.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=root) as prep:
        boards = {key: prepare(key, Path(prep) / key, cache) for key in plan["tasks"]}
        if any(b.spec != registry()[k]["spec"] for k, b in boards.items()):
            raise ValueError("Task drift")
        views = {k: public(b) for k, b in boards.items()}

        async def run_one(i, item):
            path = root / f"session-{i:04d}"
            file = path / "result.json"
            if i in prior_rows:
                return prior_rows[i]
            path.mkdir()
            provider = None
            if item["provider"] != "local":
                provider = calibration.Client(
                    item["model"], item["reasoning_effort"], audit_log=path / "transport.jsonl"
                )
                if any(item[k] != v for k, v in provider.manifest().items()):
                    raise ValueError("Provider settings changed")
            key = item["task"]
            row = await session(boards[key], views[key], item, path, provider)
            temp = path / "result.tmp"
            write(temp, row)
            temp.replace(file)
            print(
                i,
                key,
                item["model"],
                item["regime"],
                row["status"],
                row["runtime"] or "",
                flush=True,
            )
            return row

        if live:
            rows = []
            for i, item in enumerate(items[:limit], 1):
                if i in prior_rows:
                    rows.append(prior_rows[i])
                    continue
                row = await run_one(i, item)
                rows.append(row)
                reason = breaker.observe(row)
                if reason:
                    write(root / "breaker.json", {"reason": reason, "session": i})
                    return None
        else:
            slots = asyncio.Semaphore(jobs)

            async def bounded(i, item):
                async with slots:
                    return await run_one(i, item)

            rows = await asyncio.gather(
                *(bounded(i, item) for i, item in enumerate(items[:limit], 1))
            )
        if len(rows) < len(items):
            return None
        summary = dict(
            plan=plan,
            kicad=version,
            k=plan["k"],
            rows=rows,
            boards={key: render_board(b, views[key]) for key, b in boards.items()},
            views=views,
            statistics=summarize(rows, k=plan["k"]),
        )
        write(root / "summary.json", summary)
        return summary
