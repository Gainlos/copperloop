"""Same tool contract for all four arms. The final examiner owns a fresh cache."""

import asyncio
from pathlib import Path

from ..blind.workorder import digest
from ..docking import contract
from ..lineage import gateway, runtime
from ..revision import core
from ..rewire import archive, grade, order
from ..sheetdc import native
from ..transferlab.contract import need
from . import decision, participant, search, workbench

ARMS = ("keep", "fixed", "meter", "feedback")


def bundle(arm):
    need(arm in ARMS, "arm")
    body = Path(participant.__file__).read_bytes()
    entry = f'\n\ndef solve(ask):\n    return act(ask, "{arm}")\n'
    return gateway.bundle(body + entry.encode(), search=Path(search.__file__).read_bytes())


def policy(folder, image):
    archive.load(folder.parent / "v78")
    return dict(
        guest=runtime.inspect(image),
        layer=runtime.LAYER,
        previous=archive.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        arms=list(ARMS),
        tools=workbench.SCHEMAS,
        code={
            n: digest((Path(__file__).parent / (n + ".py")).read_bytes())
            for n in (
                "participant",
                "search",
                "workbench",
                "study",
                "decision",
                "../lineage/gateway",
                "../lineage/runtime",
            )
        },
        modules={arm: {k: digest(v) for k, v in bundle(arm).items()} for arm in ARMS},
        calls=gateway.LIMIT,
        candidates=order.LIMIT,
        timeout=120,
    )


async def session(base, key, arm, image, lab, destination):
    bench = workbench.Workshop(base, order.ORDERS[key], lab)
    public = gateway.Public(workbench.SCHEMAS, bench.ask)
    trial = await gateway.execute(image, bundle(arm), public=public, timeout=120)
    data = dict(key=key, arm=arm, transport=trial, ledger=bench.ledger, decision=bench.decision)
    if "issue" in trial:
        data["issue"] = trial["issue"]
    else:
        need(trial["submission"] == bench.decision and bench.decision is not None, "delivery")
        if bench.decision["action"] == "deliver":
            files = bench.tickets[bench.decision["ticket"]]
            core._write_snapshot(destination, files)
            data["delivery"] = grade.fingerprint(files)
    return data


def read(folder, ref):
    from ..docking import delivery

    need(
        folder.is_dir()
        and not folder.is_symlink()
        and {p.name for p in folder.iterdir()} == set(delivery.NAMES),
        "seven",
    )
    files = {}
    for k in delivery.NAMES:
        p = folder / k
        need(
            not p.is_symlink()
            and p.is_file()
            and p.stat().st_nlink == 1
            and p.stat().st_size <= 1_000_000,
            "file",
        )
        files[k] = p.read_bytes()
    need(grade.fingerprint(files) == ref, "handoff")
    return files


async def run(folder, image, project, out, *, reverse=False):
    need(".." not in out.parts, "path")
    core._fresh(out, (project, folder.parent))
    spec = policy(folder, image)
    locked = core._read_record(folder / "protocol.json")
    need(contract.pin(locked) == contract.pin(spec), "policy")
    base = native.files(folder.parent / "v72", project)
    out.mkdir(parents=True)
    core._write_record(out / "start.json", dict(policy=contract.pin(spec), reverse=reverse))
    bookings = [(k, a) for k in order.ORDERS for a in ARMS]
    producer = grade.Instrument()
    sessions = {}
    for k, a in bookings[::-1] if reverse else bookings:
        key = k + "-" + a
        s = await session(base, k, a, image, producer, out / key)
        core._write_record(out / (key + ".json"), s)
        sessions[key] = s
        print(key, s.get("issue", "returned"), len(s["ledger"]), flush=True)
    # The evaluator receives the saved files after the participant processes have exited.
    core._write_record(out / "previews.json", producer.snapshot())
    archive.load(folder.parent / "v78")
    examiner = grade.Instrument()
    for key, s in sessions.items():
        if "issue" in s:
            continue
        submitted = read(out / key, s["delivery"]) if "delivery" in s else None
        result = decision.inspect(examiner, base, s["key"], s["decision"], submitted)
        s["inspection"] = result
        core._write_record(out / (key + "-grade.json"), result)
        print(key, result["result"]["outcome"], flush=True)
    data = dict(
        policy=contract.pin(spec),
        reverse=reverse,
        sessions=sessions,
        previews=producer.snapshot(),
        examiner=examiner.snapshot(),
    )
    core._write_record(out / "trial.json", data)
    return data


def execute(*args, **opts):
    return asyncio.run(run(*args, **opts))
