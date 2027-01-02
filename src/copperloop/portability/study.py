"""Two fresh isolated containers per synthetic transfer. Never run upstream packages."""

import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..lineage import runtime
from ..revision import core
from ..transferlab.contract import need
from . import handoff, receipts


def protocol(folder):
    ledger, pins = receipts.bound(folder.parent / "external")
    root = Path(__file__).parent
    return dict(
        schema="pcba-transport-1",
        external=pins,
        ledger=digest(canonical(ledger)),
        fixture=digest((folder / "PLAN.md").read_bytes()),
        layer=runtime.LAYER,
        modules={
            k: digest((root / k).read_bytes())
            for k in ("receipts.py", "handoff.py", "study.py", "../lineage/runtime.py")
        },
        targets={k: v["target"] for k, v in ledger["tasks"].items()},
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "portability_policy")
    return digest(raw)


def one(image, task, target):
    try:
        record = handoff.conduct(image, task, target)
        return dict(status="confirmed", receipt=record)
    except subprocess.TimeoutExpired:
        return dict(status="unresolved", issue="timeout")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        reason = str(exc)
        if not reason.isidentifier() or len(reason) > 48:
            reason = type(exc).__name__
        return dict(status="unresolved", issue=reason)


def run(folder, guest, out):
    core._fresh(out, (folder, folder.parent / "external"))
    policy = lock(folder)
    image = runtime.inspect(guest)
    tasks = protocol(folder)["targets"]
    out.mkdir(parents=True)
    meta = dict(policy=policy, image=image)
    core._write_record(out / "inputs.json", meta)

    def transfer(k):
        row = one(image, k, tasks[k])
        core._write_record(out / (k + ".json"), row)
        print(k, row["status"], flush=True)
        return k, row

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(pool.map(transfer, sorted(tasks)))
    need(lock(folder) == policy, "changed_protocol")
    record = dict(**meta, results=results)
    core._write_record(out / "markers.json", record)
    return record
