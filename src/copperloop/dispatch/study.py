"""Seal each control as a draft. No guesses or synthetic permissions authorize a real export."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..comparator import archive, review
from ..comparator import study as rig
from ..engineering.review import fingerprint
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import contract as c
from . import package, planner


def bundle():
    return gateway.bundle(Path(__file__).with_name("participant.py").read_bytes())


def protocol(folder):
    old = folder.parent / "v62"
    need(digest((old / "results.lock").read_bytes()) == archive.RESULTS, "baseline_lock")
    links = (
        "study",
        "package",
        "contract",
        "planner",
        "participant",
        "../lineage/gateway",
        "../lineage/runtime",
        "../comparator/review",
        "../comparator/archive",
        "../transferlab/isolation",
    )
    return dict(
        schema="copperloop-station-dispatch-1",
        parent=review.pinned(old),
        baseline=archive.RESULTS,
        modules={s: digest((Path(__file__).parent / (s + ".py")).read_bytes()) for s in links},
        layer=runtime.LAYER,
        guest={k: digest(v) for k, v in bundle().items()},
        plan=digest((folder / "PLAN.md").read_bytes()),
        arms=c.LIMITS,
        worlds=c.roster(),
        tools=c.SCHEMAS,
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "dispatch_policy")
    return digest(raw)


def optimal():
    worlds = list(c.roster().values())
    return {
        str(b): {
            name: planner.plan(worlds, c.QUESTIONS, b, fixed=flag)
            for name, flag in (("fixed", True), ("adaptive", False))
        }
        for b in range(4)
    }


def catalog():
    return {k: c.solve(k) for k in c.TARGETS}


async def collect(guest, parts, out):
    modules = bundle()
    capacity = asyncio.Semaphore(3)

    async def one(key, world, arm):
        name = key + "-" + arm
        svc = c.Service(arm, world["answers"], parts)
        public = gateway.Public(c.SCHEMAS, svc.query)
        async with capacity:
            trial = await gateway.execute(guest, modules, public=public)
        core._write_record(out / (name + ".json"), trial)
        print(name, trial.get("issue") or trial["submission"]["action"], flush=True)
        return name, trial

    return dict(
        await asyncio.gather(*(one(k, w, a) for k, w in c.roster().items() for a in c.ARMS))
    )


def unpack(files):
    hot = {}
    assembly = {}
    for item in package.inspect(files):
        tag = item["station"]
        prefix = tag + "/project/"
        pcb = {path[len(prefix) :]: data for path, data in files.items() if path.startswith(prefix)}
        pin = fingerprint(pcb)
        hot[tag] = pin
        need(assembly.setdefault(pin, pcb) == pcb, "identity_collision")
    return hot, assembly


def distribute(decisions):
    drafts = {}
    designs = {}
    stored = {}
    for name, trial in decisions.items():
        if "issue" in trial:
            continue
        result = trial["submission"]
        need(
            result.keys() == {"action", "variants"} and result["action"] in ("review", "deliver"),
            "draft",
        )
        if result["action"] == "review":
            need(result["variants"] == [], "review_with_delivery")
            continue
        files = package.emit(result["variants"])
        need(canonical(package.inspect(files)) == canonical(result["variants"]), "package_readback")
        stations, assemblies = unpack(files)
        pin = fingerprint(files)
        need(stored.setdefault(pin, files) == files, "package_collision")
        drafts[name] = dict(packet=pin, stations=stations)
        for key, board in assemblies.items():
            need(designs.setdefault(key, board) == board, "board_collision")
    return drafts, designs, stored


def run(folder, image, guest, out):
    core._fresh(out, (folder.parent,))
    need(".." not in out.parts, "output")
    image = isolation.resolve(image)
    guest = runtime.inspect(guest)
    policy = lock(folder)
    parts = catalog()
    setup = dict(policy=policy, image=image, guest=guest, parts=parts)
    out.mkdir(parents=True)
    core._write_record(out / "setup.json", setup)
    results = asyncio.run(collect(guest, parts, out))
    core._write_record(out / "decisions.json", results)
    drafts, designs, stored = distribute(results)
    for code, files in stored.items():
        core._write_snapshot(out / "drafts" / code, files)
    core._write_record(out / "index.json", drafts)

    def run_board(pin):
        result = rig.evaluate("eco,left", designs[pin], image)
        core._write_record(out / (pin + ".json"), result)
        print(pin[:12], result["status"], flush=True)
        return pin, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(run_board, sorted(designs)))
    data = dict(setup=setup, decisions=results, drafts=drafts, grades=grades)
    core._write_record(out / "measurements.json", data)
    return data
