"""Prepare all cross-board submissions before a fresh, paired qualification."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..revision import core
from . import complete, controls, exporter, isolation, originals, participant, study
from .contract import JOBS, need

MODULES = ("complete", "native", "isolation", "qualification", "witness", "audit")
INCIDENT = "c1beb86eb7b49174b20f6a68e4a6dde1d4d3bac702dadd411ac55bc990e28ab1"


def artifacts(base, job, channels):
    files = controls.artifacts(base, job, channels)
    pcb = base.paths["pcb"]
    for case, submission in files.items():
        if case == "original":
            continue
        proposal = exporter.decode(submission[exporter.DESIGN], job)
        submission[pcb] = complete.metadata(submission[pcb], job, proposal)
    return files


def policy(folder):
    prefix = Path(__file__).parent
    old = folder.parent / "v45"
    need(digest((old / "results.lock").read_bytes()) == INCIDENT, "incident_binding")
    return dict(
        schema="cross-source-monitor-2",
        incident=INCIDENT,
        inherited=study.lock(old),
        sources={m: digest((prefix / (m + ".py")).read_bytes()) for m in MODULES},
        docs={name: digest((folder / name).read_bytes()) for name in ("PLAN.md", "witness.json")},
    )


def lock(folder):
    expected = canonical(policy(folder))
    need(expected == (folder / "protocol.json").read_bytes(), "transfer_policy")
    return digest(expected)


def evaluate(base, job, image, files, mode="grade"):
    material = fingerprint(files)
    try:
        receipt = complete.verify(base, job, files)
    except ValueError as exc:
        return dict(submitted=material, status="invalid_delivery", issue=str(exc))
    record = isolation.invoke(image, base, files, job=job, mode=mode)
    need("receipt" not in record or record["receipt"] == receipt, "worker_input")
    return dict(submitted=material, **record)


def run(folder, cache, image, out):
    protocol = lock(folder)
    core._fresh(out, (folder, cache))
    refs = originals.references(folder.parent)
    bases = {k: originals.load(refs, k, cache) for k in originals.COMMITS}
    image = isolation.resolve(image)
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
        for name, files in artifacts(base, job, choice["channels"]).items():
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
