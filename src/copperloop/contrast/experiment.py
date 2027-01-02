"""Exhaustive analytical decisions followed by a separate paired physical audit."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..engineering import review
from ..extension import audit, package, sandbox, trial
from ..revision import core
from ..studio import probe
from ..studio.tools import need
from . import grid, strategies


def policy(folder):
    return dict(
        schema="one-step-1",
        parent=audit.pinned(folder.parent / "v42"),
        budget=1,
        probe=digest(Path(probe.__file__).read_bytes()),
        strategies=digest(Path(strategies.__file__).read_bytes()),
        grid=digest(Path(grid.__file__).read_bytes()),
        runner=digest(Path(__file__).read_bytes()),
        plan=digest((folder / "PLAN.md").read_bytes()),
        arms=list(grid.ARMS),
        gates=list(grid.GATES),
    )


def lock(folder):
    raw = canonical(policy(folder))
    need((folder / "protocol.json").read_bytes() == raw, "changed_contrast")
    return digest(raw)


def assignments(allocation):
    return sorted({k for options in allocation["selected"].values() for k in options.values()})


def proposal(base, key):
    return package.compile_change(base, canonical(grid.draft(key)))


def freeze(folder, cache, out):
    core._fresh(out, (folder, cache))
    protocol = lock(folder)
    base = trial.original(folder.parent / "v42", cache)
    out.mkdir(parents=True)
    encoded = {}
    for i, key in enumerate(grid.population(), 1):
        encoded[key] = grid.measure(key)
        if i % 500 == 0:
            print("probed", i, file=sys.stderr, flush=True)
    core._write_record(out / "gates.json", encoded)
    allocation = grid.allocate(encoded, audit.PROTOCOL)
    designs = assignments(allocation)
    commits = {}
    for key in designs:
        files = proposal(base, key)
        commits[key] = package.verify(base, files)
    need(len({r["submitted"] for r in commits.values()}) == len(designs), "duplicate_inputs")
    need(lock(folder) == protocol, "protocol_drift")
    record = dict(
        policy=protocol,
        gates=digest(canonical(encoded)),
        source=base.source(),
        allocation=allocation,
        submissions=commits,
    )
    core._write_record(out / "assignments.json", record)
    return record


def load_plan(folder, plan):
    raw = (plan / "assignments.json").read_bytes()
    data = parse(raw)
    gates = (plan / "gates.json").read_bytes()
    need(
        data["policy"] == lock(folder)
        and data["gates"] == digest(gates)
        and canonical(data) == raw,
        "invalid_plan",
    )
    allocation = grid.allocate(parse(gates), audit.PROTOCOL)
    need(
        canonical(allocation) == canonical(data["allocation"])
        and set(assignments(allocation)) == data["submissions"].keys(),
        "unplanned_assignment",
    )
    return data


def run(folder, plan, cache, image, out):
    core._fresh(out, (folder, plan, cache))
    record = load_plan(folder, plan)
    base = trial.original(folder.parent / "v42", cache)
    image = sandbox.resolve(image)
    entries = record["submissions"]
    # Rebuild and bind *all* submissions before the first native worker.
    for key, receipt in entries.items():
        files = proposal(base, key)
        need(
            base.source() == record["source"] and package.verify(base, files) == receipt,
            "delivery_changed",
        )
    out.mkdir(parents=True)

    def check(key):
        files = proposal(base, key)
        need(review.fingerprint(files) == entries[key]["submitted"], "changed_input")
        grade = trial.evaluate(image, base, files)
        core._write_record(out / (key + ".json"), grade)
        print(key, grade["status"], file=sys.stderr, flush=True)
        return key, grade

    with ThreadPoolExecutor(max_workers=2) as pool:
        cases = dict(pool.map(check, sorted(entries)))
    need(
        record["policy"] == lock(folder)
        and digest((plan / "assignments.json").read_bytes()) == digest(canonical(record)),
        "drift",
    )
    data = dict(image=image, assignment=digest(canonical(record)), cases=cases)
    core._write_record(out / "measurements.json", data)
    return data
