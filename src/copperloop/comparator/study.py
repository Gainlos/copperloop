"""Each guest sees the replacement brief only. Seal choices, then grade saved assemblies."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import assembly, circuit, controls, orders


def bundle():
    return gateway.bundle(Path(circuit.__file__).read_bytes())


def roster():
    return [key + "/" + m for key in orders.ORDERS for m in orders.MODES]


def question(key):
    name, mode = key.split("/")
    need(mode in orders.MODES, "selection")
    return dict(
        initial=list(orders.INITIAL),
        mode=mode,
        loads=[list(orders.FIXTURES[k]) for k in orders.ORDERS[name]],
        budget=orders.BUDGET,
    )


def protocol(folder):
    modules = (
        "native",
        "assembly",
        "physical",
        "orders",
        "behavior",
        "simulation",
        "reference",
        "controls",
        "study",
    )
    files = [k + ".py" for k in modules] + [
        "../" + k + ".py"
        for k in (
            "transferlab/readback",
            "transferlab/native",
            "transferlab/isolation",
            "lineage/gateway",
            "lineage/runtime",
            "engineering/review",
            "board",
            "intake/screen",
            "blind/workorder",
            "filterbench/project",
        )
    ]
    return dict(
        schema="active-replacement-development-1",
        orders={k: question(k) for k in roster()},
        source=assembly.source().source(),
        modules={k: digest((Path(__file__).parent / k).read_bytes()) for k in files},
        guest={k: digest(v) for k, v in bundle().items()},
        runtime=runtime.LAYER,
        docs={
            name: digest((folder / name).read_bytes())
            for name in ("BRIEF.md", "PLAN.md", "SOURCES.md", "grid.json")
        },
        controls=controls.EXPECTED,
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "comparator_policy")
    return digest(raw)


async def collect(guest, out):
    rows = {}
    modules = bundle()
    for key in roster():
        spec = question(key)
        record = await gateway.execute(guest, modules, initial=spec)
        rows[key] = dict(record, request=digest(canonical(spec)))
        core._write_record(out / (key.replace("/", "-") + ".json"), rows[key])
        need(record["trace"]["closed"], "guest_cleanup")
        print(key, record.get("issue") or record["submission"]["status"], flush=True)
    return rows


def queue(rows):
    workloads = {}
    jobs = {}

    def add(key, labels, files):
        pin = fingerprint(files)
        requests, prior = workloads.setdefault(pin, (set(), files))
        need(prior == files, "assembly_identity")
        requests.update(labels)
        jobs[key] = dict(submitted=pin, loads=list(labels))

    for key in roster():
        s = rows[key].get("submission", {})
        if s.get("status") == "proposed":
            add(key, orders.ORDERS[key.split("/")[0]], assembly.emit(s["design"]))
    for label, (tags, files) in controls.assignments().items():
        add(label, tags, files)
    return jobs, {pin: (",".join(sorted(tags)), files) for pin, (tags, files) in workloads.items()}


def evaluate(job, files, image):
    raw = isolation.execute(
        "copperloop.comparator.native", image, assembly.source(), files, job, "controlled", 360
    )
    return dict(job=job, submitted=fingerprint(files), **raw)


def measure(rows, image, out):
    jobs, copies = queue(rows)
    core._write_record(out / "jobs.json", jobs)

    def grade(pin):
        job, files = copies[pin]
        record = evaluate(job, files, image)
        core._write_record(out / (pin + ".json"), record)
        print(
            pin[:12],
            job,
            record["status"],
            record.get("issue") or [v["status"] for v in record.get("responses", {}).values()],
            flush=True,
        )
        return pin, record

    with ThreadPoolExecutor(max_workers=2) as pool:
        records = dict(pool.map(grade, copies))
    return jobs, records


def run(folder, image, guest, out):
    core._fresh(out, (folder,))
    inputs = dict(
        policy=lock(folder),
        guest=runtime.inspect(guest),
        image=isolation.resolve(image),
        cases=roster(),
    )
    need(inputs["guest"] != inputs["image"], "image_roles")
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)
    rows = asyncio.run(collect(inputs["guest"], out))
    core._write_record(out / "decisions.json", rows)
    jobs, grades = measure(rows, inputs["image"], out)
    need(inputs["policy"] == lock(folder), "protocol_change")
    data = dict(inputs=inputs, decisions=rows, assignments=jobs, grades=grades)
    core._write_record(out / "measurements.json", data)
    return data
