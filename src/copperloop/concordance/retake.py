"""Reblind the original controlled copies plus role-specific counterexamples."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..engineering.review import fingerprint
from ..fieldwork import study as sources
from ..revision import core
from ..secondread import audit, study
from ..transferlab import isolation
from ..transferlab.contract import JOBS, need
from . import extra

WORKERS = {"native": "copperloop.secondread.native", "reader": "copperloop.concordance.reader"}
EXTRA = ("floating", "rail")


def protocol(folder):
    return dict(
        schema="power-symbol-retake-1",
        original=audit.pinned(folder.parent / "v53"),
        results=audit.RESULTS,
        modules={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("grounded", "reader", "retake", "extra")
        },
        plan=digest((folder / "PLAN.md").read_bytes()),
        workers=WORKERS,
        additional=list(EXTRA),
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "retake_policy")
    return digest(raw)


def corpus(folder, bases):
    old = folder.parent / "v53"
    audit.load(old)
    material = study.corpus(old, bases)
    previous = parse((old / "measurements.json").read_bytes())
    need({k: fingerprint(row) for k, row in material.items()} == previous["key"], "case_drift")
    for job in JOBS:
        baseline = material[job + "/uuid_ok"]
        base = bases[job.split("-")[0]]
        changes = extra.controls(baseline, base.paths)
        need(changes.keys() == set(EXTRA), "missing_control")
        for key, files in changes.items():
            material[job + "/" + key] = files
    return material


def run(folder, cache, image, out):
    policy = lock(folder)
    core._fresh(out, (folder, cache))
    image = isolation.resolve(image)
    bases = sources.source(folder, cache)
    cases = corpus(folder, bases)
    key = {k: fingerprint(v) for k, v in cases.items()}
    tasks = {key[k]: (k.split("/")[0], v) for k, v in cases.items()}
    need(len(tasks) == len(cases), "aliased_cases")
    nonce = secrets.token_hex(32)
    order = study.dispatch(nonce, key)
    inputs = dict(
        policy=policy,
        image=image,
        source={k: v.source() for k, v in bases.items()},
        nonce=nonce,
        order=order,
        manifest=digest(canonical(key)),
    )
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)

    def observe(pair):
        identity, reader = pair
        job, files = tasks[identity]
        base = bases[job.split("-")[0]]
        outcome = isolation.execute(WORKERS[reader], image, base, files, job, "controlled", 300)
        receipt = dict(submitted=identity, job=job, reader=reader, observed=outcome)
        core._write_record(out / (identity + "-" + reader + ".json"), receipt)
        print(identity[:10], reader, "sealed", flush=True)
        return receipt

    pairs = [(identity, reader) for identity in order for reader in WORKERS]
    with ThreadPoolExecutor(max_workers=2) as pool:
        readings = list(pool.map(observe, pairs))
    core._write_record(out / "readings.json", dict(records=readings))
    need(
        lock(folder) == policy
        and inputs["source"] == {k: v.source() for k, v in sources.source(folder, cache).items()}
        and key == {k: fingerprint(v) for k, v in cases.items()},
        "input_drift",
    )
    data = dict(inputs=inputs, records=readings, key=key)
    core._write_record(out / "measurements.json", data)
    return data
