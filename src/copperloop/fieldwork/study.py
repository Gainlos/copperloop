"""Freeze all guest decisions before native evaluation. No trial feeds its grade back."""

import asyncio
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..lineage import boundary, gateway, runtime
from ..revision import core
from ..transferlab import archive, complete, isolation, originals, qualification
from ..transferlab.contract import JOBS, need, validate
from . import queries, region, search, values

ARMS = ("full", "masked", "obstacle")


def bundle():
    return gateway.bundle(
        Path(search.__file__).read_bytes(), values=Path(values.__file__).read_bytes()
    )


def protocol(folder):
    base = folder.parent
    return dict(
        schema="spatial-query-layout-1",
        host=archive.pinned(base / "v47"),
        historical=archive.RESULTS,
        gateway=boundary.lock(base / "v50"),
        runtime=runtime.LAYER,
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={
            name: digest(Path(__file__).with_name(name + ".py").read_bytes())
            for name in ("queries", "region", "study")
        },
        guest={k: digest(v) for k, v in bundle().items()},
        jobs=list(JOBS),
        arms=list(ARMS),
        pairs=289,
        layout=131072,
        queries=32,
        submissions=1,
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "experiment_drift")
    return digest(raw)


def key(job, arm):
    return job + "/" + arm


def roster():
    return [key(job, arm) for job in JOBS for arm in ARMS]


def source(folder, cache):
    refs = originals.references(folder.parent)
    return {k: originals.load(refs, k, cache) for k in originals.COMMITS}


async def observe(job, base, image, arm, blocked, modules):
    pcb = base.snapshot[base.paths["pcb"]]
    service = queries.Service(job, pcb, masked=arm == "masked", keepout=blocked)
    public = gateway.Public(queries.SCHEMAS, service.ask)
    result = await gateway.execute(image, modules, public=public)
    return dict(result, keepout=blocked, service_calls=service.calls)


async def collect(inputs, bases, out):
    decisions = {}
    modules = bundle()
    for job in JOBS:
        base = bases[job.split("-")[0]]
        blocked = None
        for arm in ARMS:
            name = key(job, arm)
            if arm == "obstacle" and blocked is None:
                row = dict(issue="missing_reference")
            else:
                row = await observe(
                    job, base, inputs["guest"], arm, blocked if arm == "obstacle" else None, modules
                )
            decisions[name] = row
            core._write_record(out / (job + "-" + arm + ".json"), row)
            if "trace" in row:
                need(row["trace"]["closed"], "cleanup_unconfirmed")
            data = row.get("submission", {})
            if arm == "full" and data.get("channels"):
                blocked = region.obstruction(job, data["channels"])
            print(name, row.get("issue") or data["status"], row.get("service_calls"), flush=True)
    return decisions


def grade(base, job, image, row):
    if "issue" in row:
        return dict(
            status="dependency" if row["issue"] == "missing_reference" else "runtime_error",
            issue=row["issue"],
        )
    attempt = row["submission"]
    channels = attempt["channels"]
    if not channels:
        issue = attempt["status"]
        return dict(status="budget_exhausted" if "budget" in issue else "declined", issue=issue)
    try:
        validate(job, channels)
        files = complete.compile_files(base, job, channels)
    except ValueError as exc:
        return dict(status="invalid_delivery", issue=str(exc))
    record = qualification.evaluate(base, job, image, files)
    result = dict(status=record["status"], native=record)
    if record["status"] == "pass" and row["keepout"]:
        clearance = region.inspect(job, channels, row["keepout"])
        result["region"] = clearance
        if not clearance["clear"]:
            result["status"] = "forbidden_region"
    return result


def run(folder, cache, image, guest, out):
    protocol = lock(folder)
    core._fresh(out, (folder, cache))
    bases = source(folder, cache)
    inputs = dict(
        policy=protocol,
        cases=roster(),
        image=isolation.resolve(image),
        guest=runtime.inspect(guest),
        sources={k: v.source() for k, v in bases.items()},
    )
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)
    decisions = asyncio.run(collect(inputs, bases, out))
    core._write_record(out / "decisions.json", decisions)
    records = {}
    for name in roster():
        job, arm = name.split("/")
        record = grade(bases[job.split("-")[0]], job, inputs["image"], decisions[name])
        records[name] = record
        core._write_record(out / (job + "-" + arm + "-grade.json"), record)
        print(name, record["status"], flush=True)
    need(
        protocol == lock(folder)
        and inputs["sources"] == {k: v.source() for k, v in source(folder, cache).items()},
        "input_drift",
    )
    data = dict(inputs=inputs, decisions=decisions, grades=records)
    core._write_record(out / "measurements.json", data)
    return data
