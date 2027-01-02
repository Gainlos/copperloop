"""Seal plans first. Independent workers then grade unique (fixture, files) pairs."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering.review import fingerprint
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import controls, native, participant, planner, request

ORDERS = ("balanced", "headroom", "fault", "shared", "conflict")
MODES = ("carry", "fixed", "middle", "joint")
BUDGET = 1_000_000


def bundle():
    return gateway.bundle(
        Path(participant.__file__).read_bytes(), planner=Path(planner.__file__).read_bytes()
    )


def roster():
    return [key + "/" + mode for key in ORDERS for mode in MODES]


def profile(key):
    need(key in ORDERS, "order")
    return "balanced" if key == "shared" else key


def question(order, mode):
    need(mode in MODES, "strategy")
    return request.spec(profile(order), mode, order == "shared", BUDGET)


def protocol(folder):
    modules = (
        "study",
        "limits",
        "nodal",
        "screen",
        "spice",
        "replay",
        "inspection",
        "native",
        "carrier",
        "drawing",
        "layout",
        "controls",
        "request",
    )
    return dict(
        schema="two-input-adc-development-1",
        orders=list(ORDERS),
        modes=list(MODES),
        budget=BUDGET,
        controls=controls.EXPECTED,
        source=native.source().source(),
        runtime=runtime.LAYER,
        guest={k: digest(raw) for k, raw in bundle().items()},
        modules={k: digest(Path(__file__).with_name(k + ".py").read_bytes()) for k in modules},
        dependencies={
            k: digest((Path(__file__).parent.parent / k).read_bytes())
            for k in (
                "board.py",
                "transferlab/board.py",
                "transferlab/contract.py",
                "transferlab/native.py",
                "transferlab/readback.py",
                "transferlab/preservation.py",
                "transferlab/isolation.py",
                "secondread/artifacts.py",
                "lineage/gateway.py",
                "lineage/runtime.py",
            )
        },
        docs={k: digest((folder / k).read_bytes()) for k in ("BRIEF.md", "PLAN.md")},
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "adc_policy")
    return digest(raw)


async def collect(guest, out):
    data = {}
    modules = bundle()
    for key in roster():
        spec = question(*key.split("/"))
        record = await gateway.execute(guest, modules, initial=spec)
        row = dict(record, request=digest(canonical(spec)))
        core._write_record(out / (key.replace("/", "-") + ".json"), row)
        data[key] = row
        need(row["trace"]["closed"], "cleanup_unconfirmed")
        print(key, row.get("issue") or row["submission"]["status"], flush=True)
    return data


def expand(order, proposal):
    if proposal["status"] != "proposed":
        return {}
    slots = proposal["positions"]
    need(
        type(slots) is dict and slots.keys() == ({"A", "B"} if order == "shared" else {"A"}),
        "missing_assembly",
    )
    return {
        k: (profile(order) + "/" + k, native.emit(proposal["design"], v, proposal["thresholds"]))
        for k, v in sorted(slots.items())
    }


def inputs_for(decisions):
    copies = {}
    assignments = {}

    def add(job, raw):
        submission = fingerprint(raw)
        key = digest(canonical([job, submission]))
        copies[key] = (job, raw)
        return key

    for key in roster():
        row = decisions[key]
        if "issue" in row:
            assignments[key] = {}
            continue
        try:
            files = expand(key.split("/")[0], row["submission"])
            assignments[key] = {tag: add(job, raw) for tag, (job, raw) in files.items()}
        except (ValueError, KeyError, TypeError, IndexError):
            assignments[key] = None
    control = {k: add(job, raw) for k, (job, raw) in controls.assignments().items()}
    return assignments, control, copies


def evaluate(job, raw, image):
    result = isolation.execute(
        "copperloop.multiplex.native", image, native.source(), raw, job, "controlled", 300
    )
    return dict(job=job, submitted=fingerprint(raw), **result)


def run(folder, image, guest, out):
    policy = lock(folder)
    core._fresh(out, (folder,))
    inputs = dict(
        policy=policy, image=isolation.resolve(image), guest=runtime.inspect(guest), cases=roster()
    )
    need(inputs["image"] != inputs["guest"], "image_roles")
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)
    decisions = asyncio.run(collect(inputs["guest"], out))
    core._write_record(out / "decisions.json", decisions)
    assignments, control, copies = inputs_for(decisions)
    core._write_record(out / "jobs.json", dict(assignments=assignments, controls=control))

    def grade(key):
        job, raw = copies[key]
        record = evaluate(job, raw, inputs["image"])
        core._write_record(out / (key + ".json"), record)
        print(key[:10], job, record["status"], flush=True)
        return key, record

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(grade, copies))
    need(lock(folder) == policy, "changed_policy")
    data = dict(
        inputs=inputs, decisions=decisions, assignments=assignments, controls=control, grades=grades
    )
    core._write_record(out / "measurements.json", data)
    return data
