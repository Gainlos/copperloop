"""Custody, one-use trial reservations, and two-at-a-time execution without grading."""

import asyncio
import time
from pathlib import Path

from ..blind import baselines, kit, vault
from ..blind.grade import snapshot
from ..blind.workorder import canonical, digest, parse
from . import admission, protocol, session
from .admission import write


def files(source):
    return {k: digest(v) for k, v in snapshot(source).items()}


def runner_lock(plan, receipt):
    root = Path(__file__).parent
    return dict(
        plan_sha256=digest(plan.read_bytes()),
        admission_sha256=digest(canonical(receipt)),
        sources={
            name: digest((root / name).read_bytes())
            for name in ("driver.py", "admission.py", "stats.py", "verify.py")
        },
    )


def register(plan, lock, probe, out):
    receipt = admission.verify(probe, plan, lock)
    write(out, runner_lock(plan, receipt))


def open_cohort(plan, lock, probe, registration, custodian, out, *, live):
    if not live:
        raise ValueError("issuing a cohort requires --live")
    receipt = admission.verify(probe, plan, lock)
    if canonical(runner_lock(plan, receipt)) != registration.read_bytes():
        raise ValueError("runner_drift")
    protocol.check_provider()
    if set(vault.verify(custodian, lock).values()) != {"sealed"}:
        raise ValueError("products_already_exposed")
    if out.resolve().is_relative_to(custodian.resolve()):
        raise ValueError("private_destination")
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for source, name in (
        (plan, "plan.json"),
        (registration, "registration.json"),
        (probe / "receipt.json", "admission.json"),
    ):
        (out / name).write_bytes(source.read_bytes())
    for key in vault.IDS:
        vault.issue(custodian, lock, key, out / "kits" / key)
    write(
        out / "issued.json", dict(registered=digest(registration.read_bytes()), issued=time.time())
    )
    (out / "sessions").mkdir()


def inputs(root, lock, registration):
    plan = root / "plan.json"
    plan_id = protocol.ensure(plan, lock)
    cfg = parse(plan.read_bytes())
    receipt = parse((root / "admission.json").read_bytes())
    issued = parse((root / "issued.json").read_bytes())
    if not (
        receipt["passed"] is True
        and receipt["plan"] == plan_id
        and 0 <= issued["issued"] - receipt["finished"] <= 3600
        and issued["registered"] == digest(registration.read_bytes())
        and (root / "registration.json").read_bytes()
        == registration.read_bytes()
        == canonical(runner_lock(plan, receipt))
    ):
        raise ValueError("runner_lock")
    tasks = {}
    for key, expected in cfg["products"].items():
        task = vault.read_task(root / "kits" / key)
        if task["id"] != key or kit.bundle_id(task) != expected:
            raise ValueError("different_kit")
        tasks[key] = task
    return tasks, cfg


def empty(status, reason):
    return dict(
        status=status,
        reason=reason,
        events=[],
        elapsed_s=None,
        input_tokens=None,
        output_tokens=None,
        previews=None,
    )


def stopped(history, arm):
    fails = 0
    for r in history:
        if any(e["http"] in (401, 403, 429) for e in r["events"]):
            return "shared_http"
        if r["arm"] == arm and r["status"] != "unrun":
            fails = fails + 1 if r["status"] == "runtime_error" else 0
    return "consecutive_runtime_errors" if fails >= 2 else None


def baseline(task, arm, folder):
    start = time.monotonic()
    data = baselines.choose(task, arm)
    kit.write(folder / "delivery", kit.artifacts(task["id"], canonical(data)))
    result = empty("delivered", None)
    result.update(elapsed_s=round(time.monotonic() - start, 3), previews=0)
    return result


async def trial(root, row, task, models, reason, request):
    folder = root / "sessions" / row["id"]
    target = folder / "trial.json"
    arm = row["arm"]
    manifest = dict(**row, kit=kit.bundle_id(task), config=models.get(arm))
    if target.exists():
        record = parse(target.read_bytes())
        if any(record[k] != v for k, v in manifest.items()):
            raise ValueError("trial_identity")
        return record
    if folder.exists():
        # Recover interrupted reservations without replaying a charged model call.
        result = empty("runtime_error", "interrupted")
    else:
        folder.mkdir()
        write(folder / "reserved.json", manifest)
        if reason:
            result = empty("unrun", reason)
        elif arm in protocol.BASELINES:
            result = baseline(task, arm, folder)
        else:
            try:
                result = await session.play(task, models[arm], folder, request=request)
            except Exception:
                # Backend exceptions may contain provider text. Never archive it.
                result = empty("runtime_error", "unexpected")
    if result["status"] == "delivered":
        result["submitted"] = files(folder / "delivery")
    record = manifest | result
    write(target, record)
    return record


async def batch(root, tasks, cfg, *, request):
    models = {m["model"]: m for m in cfg["models"]}
    rows = cfg["order"]
    result = []
    for start in range(0, len(rows), 2):
        pair = rows[start : start + 2]
        results = await asyncio.gather(
            *(
                trial(root, r, tasks[r["product"]], models, stopped(result, r["arm"]), request)
                for r in pair
            )
        )
        result.extend(results)
        print(
            "closed",
            len(result),
            "of",
            len(rows),
            "requests",
            sum(len(r["events"]) for r in result),
            "transport_errors",
            sum(r["status"] == "runtime_error" for r in result),
            flush=True,
        )
    write(root / "closed.json", {r["id"]: digest(canonical(r)) for r in result})
    return result


def run(root, lock, registration, *, live):
    import fcntl

    if not live:
        raise ValueError("provider traffic requires --live")
    tasks, cfg = inputs(root, lock, registration)
    protocol.check_provider()
    with (root / ".run").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root / "closed.json").exists():
            raise ValueError("cohort_closed")
        asyncio.run(batch(root, tasks, cfg, request=session.send))
