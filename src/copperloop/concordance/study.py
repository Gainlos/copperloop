"""Re-examine only the eight specified archived full and masked submissions."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..fieldwork import archive as findings
from ..fieldwork import study as fieldwork
from ..revision import core
from ..revisionlab import archive as revisions
from ..transferlab import complete, isolation
from ..transferlab.contract import JOBS, need


def roster():
    return [job + "/" + arm for job in JOBS for arm in ("full", "masked")]


def protocol(folder):
    return dict(
        schema="paired-bridge-evidence-1",
        cases=roster(),
        prior=[findings.RESULTS, revisions.RESULTS],
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("proof", "study", "worker")
        },
        max_alternatives=1024,
    )


def lock(folder):
    record = canonical(protocol(folder))
    need(record == (folder / "protocol.json").read_bytes(), "bridge_policy")
    return digest(record)


def run(folder, cache, image, out):
    policy = lock(folder)
    core._fresh(out, (folder, cache))
    revisions.load(folder.parent / "v52")
    initial = parse((folder.parent / "v51/measurements.json").read_bytes())
    image = isolation.resolve(image)
    bases = fieldwork.source(folder, cache)
    inputs = dict(
        policy=policy,
        image=image,
        sources={k: v.source() for k, v in bases.items()},
        cases=roster(),
    )
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)

    def one(key):
        job = key.split("/")[0]
        base = bases[job.split("-")[0]]
        cells = initial["decisions"][key]["submission"]["channels"]
        files = complete.compile_files(base, job, cells)
        receipt = complete.verify(base, job, files)
        need(receipt == initial["grades"][key]["native"]["receipt"], "case_drift")
        outcome = isolation.execute(
            "copperloop.concordance.worker", image, base, files, job, "grade", 300
        )
        data = dict(submitted=receipt["submitted"], **outcome)
        core._write_record(out / (key.replace("/", "-") + ".json"), data)
        print(key, outcome["status"], outcome.get("issue", ""), flush=True)
        return key, data

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = dict(pool.map(one, roster()))
    need(
        lock(folder) == policy
        and inputs["sources"]
        == {k: v.source() for k, v in fieldwork.source(folder, cache).items()},
        "input_drift",
    )
    data = dict(inputs=inputs, rows=rows)
    core._write_record(out / "measurements.json", data)
    return data
