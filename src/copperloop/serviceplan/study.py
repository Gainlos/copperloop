"""Locked guest modules, isolated sessions and a separate project handoff."""

import asyncio
import time
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..revision import core
from ..servicebench import policy, revision, runner
from ..transferlab.contract import need
from . import participant, workshop

ARMS = ("keep", "fixed", "nominal", "feedback", "corners")


def bundle(arm):
    need(arm in ARMS, "arm")
    return gateway.bundle(
        Path(participant.__file__).read_bytes()
        + f'\n\ndef solve(ask):\n    return act(ask,"{arm}")\n'.encode()
    )


def protocol(folder, image):
    runner.load(folder.parent / "v85")
    return dict(
        guest=runtime.inspect(image),
        layer=runtime.LAYER,
        prior=runner.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        arms=list(ARMS),
        tools=workshop.SCHEMAS,
        code={
            n: digest((Path(__file__).parent / (n + ".py")).read_bytes())
            for n in (
                "participant",
                "workshop",
                "study",
                "judge",
                "../lineage/gateway",
                "../lineage/runtime",
            )
        },
        modules={a: {n: digest(raw) for n, raw in bundle(a).items()} for a in ARMS},
        timeout=120,
        attempts=workshop.LIMIT,
        calls=gateway.LIMIT,
    )


async def session(point, arm, image):
    shop = workshop.Workshop(policy.conditions(point))
    public = gateway.Public(workshop.SCHEMAS, shop.ask)
    t = time.perf_counter_ns()
    trial = await gateway.execute(image, bundle(arm), public=public, timeout=120)
    data = dict(
        transport=trial,
        elapsed_ms=(time.perf_counter_ns() - t) // 1000000,
        ledger=shop.ledger,
        decision=shop.decision,
    )
    if "issue" in trial:
        data["issue"] = trial["issue"]
    else:
        need(
            shop.decision is not None and pin(trial["submission"]) == pin(shop.decision), "decision"
        )
    return data


async def run(folder, image, project, out, *, reverse=False):
    need(".." not in out.parts, "path")
    core._fresh(out, (folder.parent, project))
    spec = protocol(folder, image)
    need(pin(spec) == pin(core._read_record(folder / "protocol.json")), "policy")
    _, prior = runner.load(folder.parent / "v85")
    files = core._read_snapshot(project, prior["summary"]["files"])
    out.mkdir(parents=True)
    core._write_record(out / "start.json", dict(protocol=pin(spec), reverse=reverse))
    sessions = {}
    generated = {}
    keys = [(name, arm) for name in policy.SELECTED for arm in ARMS]
    for name, arm in keys[::-1] if reverse else keys:
        key = name + "-" + arm
        data = await session(policy.SELECTED[name], arm, image)
        if "issue" not in data and "parts" in data["decision"]:
            parts = data["decision"]["parts"]
            code = pin(parts)
            if code not in generated:
                generated[code] = revision.replace(files, parts)
            submitted = generated[code]
            core._write_snapshot(out / key, submitted)
            data["handoff"] = core._index(submitted)
        sessions[key] = data
        core._write_record(out / (key + ".json"), data)
        print(key, data.get("issue", data["decision"]), len(data["ledger"]), flush=True)
    trial = dict(sessions=sessions, protocol=pin(spec), reverse=reverse)
    core._write_record(out / "trial.json", trial)
    return trial


def execute(*args, **kwargs):
    return asyncio.run(run(*args, **kwargs))
