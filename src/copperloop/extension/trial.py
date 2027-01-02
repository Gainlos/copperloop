"""Generate the fixed reference comparisons and execute independent, bounded workers."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..filterbench import experiment
from ..revision import core
from ..suite.pack import require
from . import controls, package, sandbox, solver

EXPECTED = {
    "lowpass": "pass",
    "divider": "pass",
    "unchanged": "invalid_delivery",
    "scalar_only": "invalid_delivery",
    "bill": "invalid_delivery",
    "rules": "invalid_delivery",
    "untracked": "invalid_delivery",
    "open_circuit": "physical_failure",
    "short_circuit": "physical_failure",
    "ripple": "electrical_failure",
    "slow": "electrical_failure",
    "nominal": "electrical_failure",
    "short_current": "electrical_failure",
    "original_load": "electrical_failure",
    "engine_outage": "unresolved",
    "search": None,
}
BUDGET = 256
MODULES = (
    "schema",
    "package",
    "layout",
    "schematic",
    "controls",
    "solver",
    "readback",
    "footprints",
    "symbols",
    "electrical",
    "trial",
    "worker",
    "sandbox",
)


def policy(folder):
    src = Path(__file__).parent
    parent = experiment.lock(folder.parent / "v41")
    return dict(
        schema="sns07-extension-1",
        parent=parent,
        kit={name: digest((folder / name).read_bytes()) for name in ("BRIEF.md", "PLAN.md")},
        code={name: digest((src / (name + ".py")).read_bytes()) for name in MODULES},
        expected=EXPECTED,
        budget=BUDGET,
        kicad="10.0.8",
        ngspice="44.2",
    )


def lock(folder):
    blob = canonical(policy(folder))
    require(blob == (folder / "protocol.json").read_bytes(), "changed_extension")
    return digest(blob)


def original(folder, cache):
    lock(folder)
    base, _ = experiment.record(folder.parent / "v41", cache)
    return base


def evaluate(image, base, files, mode="grade"):
    submitted = review.fingerprint(files)
    try:
        package.verify(base, files)
    except ValueError as exc:
        return dict(status="invalid_delivery", issue=str(exc), submitted=submitted)
    result = sandbox.invoke(image, base, files, mode=mode)
    require(result.get("receipt", {}).get("submitted", submitted) == submitted, "worker_identity")
    return dict(**result, submitted=submitted)


def run(folder, cache, image, out):
    protocol = lock(folder)
    core._fresh(out, (folder, cache))
    base = original(folder, cache)
    image = sandbox.resolve(image)
    inputs = controls.artifacts(base)
    choice = solver.solve(base.snapshot[base.paths["pcb"]], BUDGET)
    if choice["design"]:
        inputs["search"] = package.compile_change(base, canonical(choice["design"]))
    else:
        inputs["search"] = None
    inputs["engine_outage"] = inputs["lowpass"]
    require(inputs.keys() == EXPECTED.keys(), "wrong_roster")
    out.mkdir(parents=True)
    receipt = dict(
        image=image,
        policy=protocol,
        source=base.source(),
        solver=choice,
        submissions={k: review.fingerprint(v) if v else None for k, v in inputs.items()},
    )
    core._write_record(out / "inputs.json", receipt)

    def one(key):
        mode = "engine_outage" if key == "engine_outage" else "grade"
        files = inputs[key]
        result = (
            evaluate(image, base, files, mode)
            if files is not None
            else dict(status="no_submission", submitted=None)
        )
        core._write_record(out / (key + ".json"), result)
        print(key, result["status"], result.get("issue", ""), flush=True)
        return key, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        cases = dict(pool.map(one, EXPECTED))
    require(
        lock(folder) == protocol and original(folder, cache).source() == base.source(),
        "protocol_drift",
    )
    data = dict(**receipt, cases=cases)
    core._write_record(out / "measurements.json", data)
    return data
