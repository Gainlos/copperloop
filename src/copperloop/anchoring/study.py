"""Repeat only the corrected static read. Keep prior native evidence fixed."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..concordance import recheck, retake
from ..engineering.review import fingerprint
from ..fieldwork.study import source
from ..revision import core
from ..secondread.study import dispatch
from ..transferlab import isolation
from ..transferlab.contract import need


def protocol(folder):
    return dict(
        schema="incremental-ground-contact-1",
        policy=recheck.pinned(folder.parent / "v56"),
        records=recheck.RESULTS,
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("worker", "contact", "study")
        },
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "contact_policy")
    return digest(raw)


def run(folder, cache, image, out):
    policy = lock(folder)
    core._fresh(out, (folder, cache))
    previous = folder.parent / "v56"
    recheck.load(previous)
    archive = parse((previous / "measurements.json").read_bytes())
    image = isolation.resolve(image)
    need(image == archive["inputs"]["image"], "image")
    bases = source(folder, cache)
    cases = retake.corpus(previous, bases)
    key = {k: fingerprint(v) for k, v in cases.items()}
    need(key == archive["key"], "case_drift")
    tasks = {key[k]: (k.split("/")[0], v) for k, v in cases.items()}
    nonce = secrets.token_hex(32)
    order = dispatch(nonce, key)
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

    def read(identity):
        job, files = tasks[identity]
        base = bases[job.split("-")[0]]
        observation = isolation.execute(
            "copperloop.anchoring.worker", image, base, files, job, "controlled", 120
        )
        receipt = dict(job=job, submitted=identity, observed=observation)
        core._write_record(out / (identity + ".json"), receipt)
        print(identity[:10], "sealed", flush=True)
        return receipt

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(read, order))
    need(
        policy == lock(folder)
        and inputs["source"] == {k: v.source() for k, v in source(folder, cache).items()},
        "input_drift",
    )
    data = dict(inputs=inputs, records=results)
    core._write_record(out / "measurements.json", data)
    return data
