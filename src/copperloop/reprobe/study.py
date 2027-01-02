"""Freeze all digital decisions before rebuilding and grading any received design."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import archive, complete, electrical, isolation, originals
from ..transferlab.contract import JOBS, need
from . import changes
from . import contract as c


def bundle():
    return gateway.bundle(
        Path(__file__).with_name("participant.py").read_bytes(),
        electrical=Path(electrical.__file__).read_bytes(),
    )


def policy(folder):
    home = Path(__file__).parent
    files = (
        "contract",
        "analytic",
        "instrument",
        "native",
        "changes",
        "study",
        "participant",
        "inventory",
        "../lineage/gateway",
        "../lineage/runtime",
        "../transferlab/archive",
        "../transferlab/native",
    )
    return dict(
        schema="sampling-replacement-1",
        source=archive.pinned(folder.parent / "v47"),
        history=archive.RESULTS,
        layer=runtime.LAYER,
        plan=digest((folder / "PLAN.md").read_bytes()),
        incident=digest((folder / "incident.json").read_bytes()),
        modules={f: digest((home / (f + ".py")).read_bytes()) for f in files},
        guest={name: digest(file) for name, file in bundle().items()},
        jobs=sorted(JOBS),
        arms=list(c.ARMS),
        limits=[c.ERROR, c.KICK, c.COST],
    )


def lock(folder):
    raw = canonical(policy(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "replacement_policy")
    return digest(raw)


async def guest(guest_image, orders, out):
    capacity = asyncio.Semaphore(3)
    files = bundle()

    async def one(key, arm):
        name = key + "-" + arm
        async with capacity:
            trial = await gateway.execute(guest_image, files, initial=c.request(orders[key], arm))
        core._write_record(out / (name + ".json"), trial)
        print(name, trial.get("issue") or trial["submission"]["status"], flush=True)
        return name, trial

    return dict(await asyncio.gather(*(one(key, arm) for key in orders for arm in c.ARMS)))


def roster(orders, decisions):
    builds = {}
    for key, order in orders.items():
        for arm in c.ARMS:
            trial = decisions[key + "-" + arm]
            if "issue" in trial or trial["submission"]["status"] != "proposed":
                continue
            sub = trial["submission"]
            ch, clock = sub["channels"], sub["schedule"]
            c.applied(order, ch, clock)
            job = order["job"]
            label = c.label(job, ch)
            info = builds.setdefault(
                label, dict(job=job, channels=ch, active=order["active"], loads={})
            )
            need(info["channels"] == ch, "collision")
            name = c.flight(order, ch, clock)
            cfg = c.fixture(order, clock)
            need(info["loads"].setdefault(name, cfg) == cfg, "collision")
    return builds


def compile_changes(previous, base, job, channels, active):
    root = previous["participants"][job]["channels"]
    before = complete.compile_files(base, job, root)
    expected = previous["submissions"][job + "/participant"]
    need(complete.verify(base, job, before)["submitted"] == expected, "starting_design")
    actual = [p | values for p, values in zip(root, channels, strict=True)]
    final = complete.compile_files(base, job, actual)
    receipt = complete.verify(base, job, final)
    review = changes.inspect(job, before, final, active)
    need(review["passed"], "unexpected_edit")
    return before, final, dict(initial=expected, scope=review, receipt=receipt)


def native(image, base, files, job, loads):
    return isolation.execute("copperloop.reprobe.native", image, base, files, job, loads, 300)


def run(folder, cache, image, guest_image, out):
    core._fresh(out, (cache, folder.parent))
    previous = c.archive_data(folder)
    refs = originals.references(folder.parent)
    bases = {k: originals.load(refs, k, cache) for k in originals.COMMITS}
    image = isolation.resolve(image)
    guest_image = runtime.inspect(guest_image)
    orders = c.orders(c.assignments(previous))
    setup = dict(
        policy=lock(folder),
        image=image,
        guest=guest_image,
        sources={k: base.source() for k, base in bases.items()},
        orders=orders,
    )
    need(setup["sources"] == previous["sources"], "source_changed")
    out.mkdir(parents=True)
    core._write_record(out / "setup.json", setup)
    decisions = asyncio.run(guest(guest_image, orders, out))
    core._write_record(out / "decisions.json", decisions)
    builds = roster(orders, decisions)

    def submit(name):
        spec = builds[name]
        job = spec["job"]
        base = bases[job.split("-")[0]]
        _, files, change = compile_changes(previous, base, job, spec["channels"], spec["active"])
        result = native(image, base, files, job, spec["loads"])
        info = dict(change=change, measurement=result)
        core._write_record(out / (name + ".json"), info)
        print(
            name,
            result.get("issue") or result["board"]["status"],
            len(result.get("loads", {})),
            flush=True,
        )
        return name, info

    with ThreadPoolExecutor(max_workers=2) as workers:
        assemblies = dict(workers.map(submit, sorted(builds)))
    result = dict(**setup, decisions=decisions, assemblies=assemblies)
    core._write_record(out / "measurements.json", result)
    return result
