"""Account for every isolated MCP attempt and independently read committed submissions."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import digest
from ..chord import matrix
from ..chord.study import execute, pin
from ..engineering.review import fingerprint
from ..ensemble import archive as group
from ..ensemble import estimate, orders, solver
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab.contract import need
from . import interface as api
from . import participant, session


def modules():
    def raw(source):
        return Path(source.__file__).read_bytes()

    return gateway.bundle(
        raw(participant), solver=raw(solver), estimate=raw(estimate), matrix=raw(matrix)
    )


def policy(folder, guest):
    root = Path(__file__).parent
    base = group.pinned(folder.parent / "v70")
    deps = (
        "participant",
        "estimate",
        "matrix",
        "solver",
        "study",
        "interface",
        "session",
        "intake",
        "../lineage/gateway",
        "../lineage/runtime",
    )
    return dict(
        schema="panel-tools-1",
        rules=group.POLICY,
        guest=guest,
        layer=runtime.LAYER,
        image=base["image"],
        code={k: digest((root / (k + ".py")).read_bytes()) for k in deps},
        guest_code={k: digest(v) for k, v in modules().items()},
        tools=session.SCHEMAS,
        order_inputs={k: api.brief(orders.pairs(k)) for k in orders.GROUPS},
        arms=list(session.ARMS),
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


async def attempt(key, arm, image):
    workshop = session.Workshop(orders.pairs(key), arm)
    public = gateway.Public(session.SCHEMAS, workshop.ask)
    trial = await gateway.execute(image, modules(), public=public, timeout=90)
    return trial, workshop


async def collect(folder, guest):
    limit = asyncio.Semaphore(3)

    async def one(key, arm):
        name = key + "-" + arm
        async with limit:
            trial, service = await attempt(key, arm, guest)
        entry = dict(trial=trial, feedback=service.ledger)
        core._write_record(folder / (name + ".json"), entry)
        files = service.submitted() if service.selected else None
        if files:
            dst = folder / name
            core._write_snapshot(dst, files)
            need(api.directory(dst) == files, "readback")
        print(name, trial.get("issue") or trial["submission"]["action"], service.probes, flush=True)
        return name, entry, files

    sessions = {}
    delivered = {}
    for name, row, files in await asyncio.gather(
        *(one(k, a) for k in orders.GROUPS for a in session.ARMS)
    ):
        sessions[name] = row
        if files:
            project = api.board(files)
            need(delivered.setdefault(fingerprint(project), project) == project, "board_identity")
    return sessions, delivered


def run(folder, out):
    config = core._read_record(folder / "protocol.json")
    guest = runtime.inspect(config["guest"])
    need(guest != config["image"] and policy(folder, guest) == config, "participant_identity")
    core._fresh(out, (folder.parent,))
    out.mkdir(parents=True)
    core._write_record(out / "protocol.json", config)
    sessions, panels = asyncio.run(collect(out, guest))
    core._write_record(out / "sessions.json", sessions)

    def measure(k):
        record = execute(panels[k], config["image"])
        core._write_record(out / (k + ".json"), record)
        print(k[:12], record["status"], flush=True)
        return k, record

    with ThreadPoolExecutor(3) as pool:
        records = dict(pool.map(measure, panels))
    need(policy(folder, guest) == config, "runtime_change")
    result = dict(policy=pin(config), sessions=sessions, measurements=records)
    core._write_record(out / "trials.json", result)
    return result
