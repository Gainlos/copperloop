"""Two complete physical replays on one fixed development circuit, without model traffic."""

import re
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..engineering import review
from ..pool import runner
from ..revision import core
from ..suite.pack import require
from . import catalogue, physical, project, worker

SOURCES = (
    "experiment.py",
    "project.py",
    "physical.py",
    "worker.py",
    "catalogue.py",
    "electrical.py",
)
PRIOR = (
    "board.py",
    "intake/fetch.py",
    "intake/screen.py",
    "pool/catalog.py",
    "pool/study.py",
    "engineering/review.py",
    "revision/core.py",
    "blind/workorder.py",
)
UPSTREAM = "upstream"
CONTROL = {
    "board_only": "cad_disagreement",
    "schematic_only": "cad_disagreement",
    "wrong_order": "order_disagreement",
    "rule_edit": "protected_file",
    "missing_notice": "unexpected_files",
    "extra_file": "unexpected_files",
    "moved_copper": "outside_c5",
}


def policy(folder):
    src = Path(__file__).parent
    return dict(
        schema="copperloop-filter-qualification-1",
        intake=runner.PROTOCOL,
        results=runner.RESULTS,
        inputs={k: digest((folder / k).read_bytes()) for k in ("PLAN.md", "components.json")},
        code={k: digest((src / k).read_bytes()) for k in SOURCES}
        | {k: digest((src.parent / k).read_bytes()) for k in PRIOR},
        kicad="10.0.8",
        ngspice="44.2",
        negative=CONTROL,
    )


def lock(folder):
    raw = canonical(policy(folder))
    require((folder / "protocol.json").read_bytes() == raw, "changed_filter_policy")
    return digest(raw)


def record(folder, cache):
    lock(folder)
    design = project.original(folder.parent, cache)
    parts = catalogue.items(folder)
    return design, parts


def mutations(design, parts):
    ordered = sorted(parts.values(), key=lambda p: p["uf"])
    raw = project.propose(design, ordered[0])
    pcb, sch, pro = [design.paths[k] for k in ("pcb", "schematic", "project")]
    yield "board_only", raw | {sch: design.snapshot[sch]}
    yield "schematic_only", raw | {pcb: design.snapshot[pcb]}
    yield "wrong_order", raw | {project.BOM: project.order(ordered[-1])}
    settings = parse(raw[pro])
    settings["board"]["design_settings"]["rules"]["min_clearance"] = 0.0001
    edited = canonical(settings)
    require(edited != raw[pro], "rule_mutation")
    yield "rule_edit", raw | {pro: edited}
    yield "missing_notice", {k: v for k, v in raw.items() if k != "LICENSE"}
    yield "extra_file", raw | {"extra.txt": b"ignore this file"}
    board, n = re.subn(rb"(\(segment\s+\(start\s+)[-0-9.]+", rb"\g<1>999", raw[pcb], count=1)
    require(n == 1 and raw[pcb] != board, "missing_segment")
    yield "moved_copper", raw | {pcb: board}


def controls(design, parts):
    verdicts = {}
    for k, raw in mutations(design, parts):
        try:
            project.inspect(design, raw, parts)
        except ValueError as exc:
            verdicts[k] = dict(submitted=review.fingerprint(raw), reason=str(exc))
        else:
            verdicts[k] = dict(submitted=review.fingerprint(raw), reason="missed")
    return verdicts


def cad(image, design, raw, value):
    return worker.staged(image, dict(stage="cad", paths=design.paths, value=value), raw)


def spice(image, uf):
    return worker.staged(image, dict(stage="spice", uf=uf))


def same_circuit(current, base, recorded, value):
    if "issue" in current or "issue" in base:
        return False
    try:
        physical.check(current, base, recorded, value)
        return True
    except ValueError:
        return False


def run(folder, cache, image, out):
    core._fresh(out, (folder, cache))
    identity = lock(folder)
    design, parts = record(folder, cache)
    image = worker.resolve(image)
    out.mkdir(parents=True)
    base = cad(image, design, design.snapshot, project.BASE)
    core._write_record(out / "upstream.json", base)
    jobs = {}
    tests = {}
    negative = controls(design, parts)
    for key, item in [(UPSTREAM, None), *parts.items()]:
        if item is None:
            receipt = dict(submitted=design.source(), value=project.BASE)
            state = base
        else:
            raw = project.propose(design, item)
            receipt = project.inspect(design, raw, parts)
            state = cad(image, design, raw, receipt["value"])
        value = receipt["value"]
        confirmed = same_circuit(state, base, design.recorded, value)
        if confirmed and value not in tests:
            tests[value] = spice(image, float(state["value"][:-1]))
            core._write_record(out / (value + ".json"), tests[value])
        result = dict(receipt=receipt, cad=state)
        jobs[key] = result
        core._write_record(out / ("case-" + key + ".json"), result)
        print(
            key,
            "verified" if confirmed else "unconfirmed",
            tests.get(value, {}).get("status", "unresolved"),
            flush=True,
        )
    require(
        identity == lock(folder) and record(folder, cache)[0].source() == design.source(),
        "policy_drift",
    )
    payload = dict(policy=identity, image=image, controls=negative, runs=jobs, simulation=tests)
    core._write_record(out / "measurements.json", payload)
    return payload
