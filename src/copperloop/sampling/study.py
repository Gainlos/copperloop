"""Two copies of each submitted monitor, with the same ROM on both."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..lineage import gateway, runtime
from ..multiplex import native, planner, request, validation
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import contract as cfg
from . import participant, predictor

MODES = ("keep", "clock", "board", "joint")
BUDGET = 1_000_000


def bundle():
    return gateway.bundle(
        Path(participant.__file__).read_bytes(),
        planner=Path(planner.__file__).read_bytes(),
        predictor=Path(predictor.__file__).read_bytes(),
    )


def roster():
    return [order + "/" + m for order in cfg.ORDERS for m in MODES]


def question(key):
    order, mode = key.split("/")
    need(mode in MODES, "strategy")
    hold, deadline, initial = cfg.ORDERS[order]
    return dict(
        spec=request.spec("balanced", "joint", True, BUDGET),
        mode=mode,
        design=list(cfg.BASE[0]),
        sites=list(cfg.BASE[1:]),
        timing=list(initial),
        cuts=list(cfg.CUTS),
        hold_pf=hold,
        ron_k=1,
        gap_us=cfg.GAP,
        deadline_us=deadline,
        error=cfg.ERROR,
        margin=cfg.MARGIN,
        axes=list(map(list, (cfg.WAITS, cfg.WINDOWS, cfg.READS))),
    )


def protocol(folder):
    files = ("study", "native", "contract", "dynamic", "switch", "planner", "reference")
    return dict(
        schema="development-sampler-1",
        static=validation.pinned(folder.parent / "v58"),
        questions={k: digest(canonical(question(k))) for k in roster()},
        source=native.source().source(),
        guest={k: digest(v) for k, v in bundle().items()},
        runtime=runtime.LAYER,
        files={
            k: digest((Path(__file__).parent / k).read_bytes())
            for k in [f"{n}.py" for n in files]
            + ["../firmware/cpu.py", "../multiplex/atlas.py", "../multiplex/validation.py"]
        },
        docs={
            n: digest((folder / n).read_bytes())
            for n in ("BRIEF.md", "PLAN.md", "feasibility.json")
        },
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "sampler_policy")
    return digest(raw)


def emit(plan, version):
    site = plan["sites"][("A", "B").index(version)]
    return native.emit(plan["design"], site, list(cfg.CUTS)) | {
        cfg.ROM: plan["firmware"].encode("ascii")
    }


def queue(rows):
    jobs = {}
    copies = {}
    for key in roster():
        plan = rows[key].get("submission", {})
        jobs[key] = {}
        if plan.get("status") != "proposed":
            continue
        for ver in ("A", "B"):
            files = emit(plan, ver)
            job = key.split("/")[0] + "/" + ver
            ident = digest(canonical([job, fingerprint(files)]))
            copies[ident] = job, files
            jobs[key][ver] = ident
    return jobs, copies


def evaluate(job, files, image):
    record = isolation.execute(
        "copperloop.sampling.native", image, native.source(), files, job, "controlled", 300
    )
    return dict(job=job, submitted=fingerprint(files), **record)


async def collect(guest, out):
    rows = {}
    modules = bundle()
    for key in roster():
        spec = question(key)
        result = await gateway.execute(guest, modules, initial=spec)
        row = dict(result, request=digest(canonical(spec)))
        core._write_record(out / (key.replace("/", "-") + ".json"), row)
        rows[key] = row
        need(row["trace"]["closed"], "cleanup_unconfirmed")
        print(key, row.get("issue") or row["submission"]["status"], flush=True)
    return rows


def run(folder, image, guest, out):
    policy = lock(folder)
    core._fresh(out, (folder,))
    inputs = dict(
        policy=policy, image=isolation.resolve(image), guest=runtime.inspect(guest), cases=roster()
    )
    need(inputs["image"] != inputs["guest"], "image_roles")
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)
    rows = asyncio.run(collect(inputs["guest"], out))
    core._write_record(out / "decisions.json", rows)
    jobs, copies = queue(rows)
    core._write_record(out / "jobs.json", jobs)

    def grade(key):
        job, files = copies[key]
        record = evaluate(job, files, inputs["image"])
        core._write_record(out / (key + ".json"), record)
        print(key[:10], job, record["status"], flush=True)
        return key, record

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(grade, copies))
    need(lock(folder) == policy, "changed_policy")
    data = dict(inputs=inputs, decisions=rows, assignments=jobs, grades=grades)
    core._write_record(out / "measurements.json", data)
    return data
