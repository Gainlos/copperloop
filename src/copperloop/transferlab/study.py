"""Prepare all cross-board submissions before a fresh, paired qualification."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..pool import runner
from ..revision import core
from . import controls, exporter, originals, participant, sandbox
from .contract import JOBS, need

MODULES = (
    "contract",
    "originals",
    "board",
    "schematic",
    "exporter",
    "participant",
    "placement",
    "selector",
    "electrical",
    "spice",
    "readback",
    "preservation",
    "sandbox",
    "worker",
    "controls",
    "study",
)


def policy(folder):
    prefix = Path(__file__).parent
    return dict(
        schema="cross-source-monitor-1",
        intake=runner.RESULTS,
        commits=originals.COMMITS,
        tasks={k: controls.roster(k) for k in JOBS},
        pairs=289,
        search=131072,
        kicad="10.0.8",
        ngspice="44.2",
        sources={m: digest((prefix / (m + ".py")).read_bytes()) for m in MODULES},
        docs={name: digest((folder / name).read_bytes()) for name in ("BRIEF.md", "PLAN.md")},
    )


def lock(folder):
    expected = canonical(policy(folder))
    need(expected == (folder / "protocol.json").read_bytes(), "transfer_policy")
    return digest(expected)


def evaluate(base, job, image, files, mode="grade"):
    material = fingerprint(files)
    try:
        receipt = exporter.verify(base, job, files)
    except ValueError as exc:
        return dict(submitted=material, status="invalid_delivery", issue=str(exc))
    record = sandbox.invoke(image, base, files, job=job, mode=mode)
    need("receipt" not in record or record["receipt"] == receipt, "worker_input")
    return dict(submitted=material, **record)


def run(folder, cache, image, out):
    protocol = lock(folder)
    core._fresh(out, (folder, cache))
    refs = originals.references(folder.parent)
    bases = {k: originals.load(refs, k, cache) for k in originals.COMMITS}
    image = sandbox.resolve(image)
    out.mkdir(parents=True)
    selected = {}
    submissions = {}
    for job in JOBS:
        base = bases[job.split("-")[0]]
        choice = participant.solve(job, base.snapshot[base.paths["pcb"]])
        selected[job] = choice
        if not choice["channels"]:
            core._write_record(
                out / "abstained.json", dict(job=job, choice=choice, policy=protocol)
            )
            raise ValueError("missing_start")
        for name, files in controls.artifacts(base, job, choice["channels"]).items():
            submissions[job + "/" + name] = files
    inputs = dict(
        policy=protocol,
        image=image,
        participants=selected,
        sources={k: v.source() for k, v in bases.items()},
        submissions={k: fingerprint(v) for k, v in submissions.items()},
    )
    core._write_record(out / "inputs.json", inputs)

    def one(key):
        job, name = key.split("/")
        base = bases[job.split("-")[0]]
        result = evaluate(
            base, job, image, submissions[key], "outage" if name == "outage" else "grade"
        )
        need(result["submitted"] == inputs["submissions"][key], "assignment_drift")
        core._write_record(out / (job + "-" + name + ".json"), result)
        print(key, result["status"], result.get("issue", ""), file=sys.stderr, flush=True)
        return key, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        records = dict(pool.map(one, submissions))
    need(
        lock(folder) == protocol
        and all(originals.load(refs, k, cache).source() == v.source() for k, v in bases.items()),
        "source_drift",
    )
    data = dict(inputs, cases=records)
    core._write_record(out / "measurements.json", data)
    return data
