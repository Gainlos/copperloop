"""Two isolated readers receive only source, submission and work order, never the case key."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..engineering.review import fingerprint
from ..fieldwork import study as sources
from ..revision import core
from ..transferlab import archive, complete, isolation
from ..transferlab.contract import JOBS, need
from . import variants

TAGS = ("uuid", "order", "split")
KINDS = tuple(tag + "_" + suffix for tag in TAGS for suffix in ("ok", "bad"))
READERS = ("native", "reader")
STATIC = "9a5f41678af51e7d3cfa5b0a87bdc1a4f96a12fe78afec3c09218fac9dde1b52"


def protocol(folder):
    modules = {
        k: digest(Path(__file__).with_name(k + ".py").read_bytes())
        for k in ("artifacts", "native", "reader", "guard", "judge", "variants", "study")
    }
    need(modules["judge"] == STATIC, "static_program_changed")
    return dict(
        schema="recipe-free-paired-audit-1",
        modules=modules,
        plan=digest((folder / "PLAN.md").read_bytes()),
        jobs=list(JOBS),
        variants=list(KINDS),
        readers=list(READERS),
        source=archive.pinned(folder.parent / "v47"),
        accepted=archive.RESULTS,
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "reader_policy")
    return digest(raw)


def corpus(folder, bases):
    source = folder.parent / "v47"
    archive.load(source)
    old = parse((source / "measurements.json").read_bytes())
    cases = {}
    for job in JOBS:
        base = bases[job.split("-")[0]]
        witness = old["cases"][job + "/participant"]
        draft = complete.compile_files(base, job, old["participants"][job]["channels"])
        need(
            witness["status"] == "pass" and witness["submitted"] == fingerprint(draft),
            "missing_seed",
        )
        material = variants.generate(draft, base.paths)
        need(material.keys() == set(KINDS), "missing_variant")
        for kind, files in material.items():
            need(
                "channels.json" not in files and files.keys() == draft.keys() - {"channels.json"},
                "unexpected_payload",
            )
            cases[job + "/" + kind] = files
    return cases


def dispatch(nonce, members):
    return sorted(members.values(), key=lambda identity: digest(canonical([nonce, identity])))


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

    def observe(pair):
        identity, reader = pair
        job, files = tasks[identity]
        base = bases[job.split("-")[0]]
        outcome = isolation.execute(
            "copperloop.secondread." + reader, image, base, files, job, "controlled", 300
        )
        receipt = dict(submitted=identity, job=job, reader=reader, observed=outcome)
        core._write_record(out / (identity + "-" + reader + ".json"), receipt)
        print(identity[:10], reader, "sealed", flush=True)
        return receipt

    pairs = [(identity, reader) for identity in order for reader in READERS]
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
