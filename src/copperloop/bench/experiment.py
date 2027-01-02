"""Collect isolated MCP decisions before compiling the native verification queue."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..lineage import gateway, runtime
from ..multiplex import planner, study
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import briefs, operator, session

CAP = 1_000_000


def bundle(mode):
    need(mode in briefs.MODES, "participant")
    script = (
        "from . import operator, planner\n\ndef solve(ask):\n"
        f"    return operator.solve(ask, {mode!r}, planner)\n"
    ).encode()
    return gateway.bundle(
        script,
        operator=Path(operator.__file__).read_bytes(),
        planner=Path(planner.__file__).read_bytes(),
    )


def roster():
    return [name + "/" + mode for name in briefs.CASES for mode in briefs.MODES]


def protocol(folder):
    root = Path(__file__).parent
    return dict(
        schema="monitor-tools-dev-1",
        parent=study.lock(folder.parent / "v58"),
        plans={s: digest((folder / s).read_bytes()) for s in ("PLAN.md", "BRIEF.md")},
        modules={
            s: digest((root / (s + ".py")).read_bytes())
            for s in ("briefs", "experiment", "session", "probe", "operator", "schemas")
        },
        cases=roster(),
        budget=CAP,
        tests=session.MAX_TESTS,
        calls=session.MAX_CALLS,
        edits=session.MAX_EDITS,
        guests={m: {n: digest(b) for n, b in bundle(m).items()} for m in briefs.MODES},
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "bench_protocol")
    return digest(raw)


async def observe(guest, key):
    name, mode = key.split("/")
    desk = session.Desk(name)
    result = await gateway.execute(guest, bundle(mode), public=desk.public())
    return dict(**result, history=desk.history)


async def collect(guest, out):
    rows = {}
    for key in roster():
        record = await observe(guest, key)
        core._write_record(out / (key.replace("/", "-") + ".json"), record)
        need(record["trace"]["closed"], "unconfirmed_cleanup")
        rows[key] = record
        print(key, record.get("issue") or record["submission"]["decision"], flush=True)
    return rows


def queue(rows):
    jobs = {}
    links = {}

    def add(order, proposal):
        mapping = {}
        for tag, (job, raw) in session.validate(order, proposal).items():
            k = digest(canonical([job, fingerprint(raw)]))
            jobs[k] = (job, raw)
            mapping[tag] = k
        return mapping

    for case in briefs.CASES:
        brief = briefs.initial(case)
        links[case] = add(brief["order"], brief["proposal"])
    for k, row in rows.items():
        if "issue" in row or row["submission"]["final"]["action"] == "refer":
            links[k] = {}
            continue
        initial = briefs.initial(k.split("/")[0])
        links[k] = add(initial["order"], row["submission"]["final"]["proposal"])
    return links, jobs


def run(folder, image, guest, out):
    stamp = lock(folder)
    core._fresh(out, (folder.parent,))
    meta = dict(
        policy=stamp, cases=roster(), image=isolation.resolve(image), guest=runtime.inspect(guest)
    )
    need(meta["image"] != meta["guest"], "image_roles")
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", meta)
    rows = asyncio.run(collect(meta["guest"], out))
    core._write_record(out / "decisions.json", rows)
    links, jobs = queue(rows)
    core._write_record(out / "jobs.json", links)

    def grade(k):
        job, raw = jobs[k]
        result = study.evaluate(job, raw, meta["image"])
        core._write_record(out / (k + ".json"), result)
        print(k[:10], job, result["status"], flush=True)
        return k, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(grade, jobs))
    need(lock(folder) == stamp, "study_change")
    data = dict(inputs=meta, decisions=rows, links=links, grades=grades)
    core._write_record(out / "measurements.json", data)
    return data
