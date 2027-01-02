"""Fresh isolated deliveries after an announcement. No board or authorization is shared."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..comparator import study as rig
from ..dispatch import archive as base
from ..dispatch import participant as first
from ..dispatch import study as dispatch
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import events as e


def bundle():
    return gateway.bundle(
        Path(__file__).with_name("participant.py").read_bytes(),
        dispatch=Path(first.__file__).read_bytes(),
    )


def policy(folder):
    home = Path(__file__).parent
    files = ("events", "dispatch", "gate", "participant", "study", "../dispatch/archive")
    root = folder.parent / "v66"
    need(digest((root / "results.lock").read_bytes()) == base.RESULTS, "parent_archive")
    return dict(
        schema="station-revisions-1",
        parent=base.pinned(root),
        reference=base.RESULTS,
        plan=digest((folder / "PLAN.md").read_bytes()),
        layer=runtime.LAYER,
        modules={f: digest((home / (f + ".py")).read_bytes()) for f in files},
        guest={k: digest(v) for k, v in bundle().items()},
        arms=e.ARMS,
        cases=e.roster(),
        tools=e.SCHEMAS,
    )


def lock(folder):
    raw = canonical(policy(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "revision_policy")
    return digest(raw)


async def collect(image, catalog, out):
    limit = asyncio.Semaphore(3)
    modules = bundle()

    async def one(k, event, arm):
        tag = k + "-" + arm
        service = e.Service(event, arm, catalog)
        public = gateway.Public(e.SCHEMAS, service.query)
        async with limit:
            trial = await gateway.execute(image, modules, public=public)
        core._write_record(out / (tag + ".json"), trial)
        print(tag, trial.get("issue") or trial["submission"]["proposal"]["action"], flush=True)
        return tag, trial

    return dict(
        await asyncio.gather(*(one(k, event, a) for k, event in e.roster().items() for a in e.ARMS))
    )


def packages(records):
    decisions = {}
    for name, trial in records.items():
        if "issue" in trial:
            continue
        for call in trial["queries"]:
            if call["name"] == "next_revision":
                decisions[name + "-initial"] = dict(submission=call["args"]["draft"]["proposal"])
        proposal = trial["submission"]["proposal"]
        if proposal["action"] != "withdraw":
            decisions[name + "-final"] = dict(submission=proposal)
    return dispatch.distribute(decisions)


def run(folder, image, guest, out):
    core._fresh(out, (folder.parent,))
    need(".." not in out.parts, "output")
    rule = lock(folder)
    image = isolation.resolve(image)
    guest = runtime.inspect(guest)
    catalog = dispatch.catalog()
    setup = dict(policy=rule, image=image, guest=guest, parts=catalog)
    out.mkdir(parents=True)
    core._write_record(out / "setup.json", setup)
    records = asyncio.run(collect(guest, catalog, out))
    core._write_record(out / "decisions.json", records)
    drafts, designs, stored = packages(records)
    core._write_record(out / "index.json", drafts)
    for key, files in stored.items():
        core._write_snapshot(out / "drafts" / key, files)

    def grade(pin):
        r = rig.evaluate("eco,left", designs[pin], image)
        core._write_record(out / (pin + ".json"), r)
        print(pin[:12], r["status"], flush=True)
        return pin, r

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(grade, sorted(designs)))
    result = dict(setup=setup, decisions=records, drafts=drafts, grades=grades)
    core._write_record(out / "measurements.json", result)
    return result
