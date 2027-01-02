"""Counterbalanced within-product budget study. No access to prior answers or grades."""

import asyncio
from pathlib import Path

from ..blind import kit, vault
from ..blind.workorder import canonical, digest, parse
from ..blind_study import driver
from ..blind_study import protocol as prior
from ..blind_study.admission import write
from . import probe, session

PROTOCOL = "copperloop-budget-1.1.2"


def order():
    slots = []
    for k in range(3):
        for position in range(3):
            for half in range(2):
                for i, model in enumerate(prior.MODELS):
                    product = (i + k + position + half) % 2
                    cap = probe.CAPS[(position + k + i + product) % 3]
                    slots.append(
                        dict(
                            id=f"b{len(slots) + 1:02d}",
                            arm=model,
                            product=vault.IDS[product],
                            cap=cap,
                            repeat=k + 1,
                        )
                    )
    return slots


def contract(lock, archive):
    path = Path(__file__).parent
    reference = archive.parent / "v34"
    old_id = prior.ensure(reference / "plan.json", lock)
    previous = parse((reference / "plan.json").read_bytes())
    admission = parse((archive / "admission.json").read_bytes())
    if (
        admission["settings"] != probe.settings()
        or [(r["model"], r["cap"]) for r in admission["trials"]]
        != [(model, c) for c in probe.CAPS for model in prior.MODELS]
        or not all(probe.admitted(r) for r in admission["trials"])
    ):
        raise ValueError("admission_failed")
    return dict(
        protocol=PROTOCOL,
        parent_plan=old_id,
        models=previous["models"],
        products=previous["products"],
        repeats=3,
        order=order(),
        output_caps=list(probe.CAPS),
        limits=session.LIMITS,
        tools=prior.tools(),
        system=prior.SYSTEM,
        admission=digest(canonical(admission)),
        transport=previous["transport"] | dict(concurrency=4, per_model=1),
        stops=previous["stops"],
        baseline="shared_v34_deterministic",
        exposure="issued_products_followup",
        scoring=previous["scoring"],
        sources={
            name: digest((path / name).read_bytes())
            for name in (
                "study.py",
                "probe.py",
                "session.py",
                "stats.py",
                "diagnostic.py",
                "score.py",
                "../blind_study/driver.py",
                "../blind_study/verify.py",
                "../blind_study/admission.py",
            )
        },
    )


def frozen(lock, archive):
    raw = (archive / "plan.json").read_bytes()
    if raw != canonical(contract(lock, archive)):
        raise ValueError("budget_plan_drift")
    return parse(raw)


def inputs(kits, cfg):
    tasks = {p: vault.read_task(kits / p) for p in vault.IDS}
    if {p: kit.bundle_id(t) for p, t in tasks.items()} != cfg["products"]:
        raise ValueError("kit_drift")
    return tasks


def record(row, cfg):
    model = next(c for c in cfg["models"] if c["model"] == row["arm"])
    return row | dict(config=model, kit=cfg["products"][row["product"]], protocol=PROTOCOL)


async def batch(root, cfg, tasks, *, request):
    done = {}
    stop = asyncio.Event()
    for slot in cfg["order"]:
        name = slot["id"]
        path = root / name
        if path.exists():
            target = path / "trial.json"
            manifest = record(slot, cfg)
            if not target.exists():
                notes = sorted(path.glob("request-*.json"))
                result = (
                    parse(notes[-1].read_bytes())
                    if notes
                    else driver.empty("runtime_error", "interrupted")
                )
                write(target, manifest | result)
            stored = parse(target.read_bytes())
            if any(stored[k] != v for k, v in manifest.items()):
                raise ValueError("reservation_identity")
            done[name] = stored
            if any(e["http"] in probe.SHARED for e in stored["events"]):
                stop.set()

    async def lane(model):
        history = []
        for slot in cfg["order"]:
            if slot["arm"] != model:
                continue
            name = slot["id"]
            if name in done:
                history.append(done[name])
                continue
            path = root / name
            path.mkdir()
            manifest = record(slot, cfg)
            write(path / "reserved.json", manifest)
            reason = "shared_http" if stop.is_set() else driver.stopped(history, model)
            if reason:
                result = driver.empty("unrun", reason)
            else:
                try:
                    result = await session.play(
                        tasks[slot["product"]],
                        manifest["config"],
                        path,
                        slot["cap"],
                        request=request,
                    )
                except Exception:
                    notes = sorted(path.glob("request-*.json"))
                    result = (
                        parse(notes[-1].read_bytes())
                        if notes
                        else driver.empty("runtime_error", "unexpected")
                    )
                if any(e["http"] in probe.SHARED for e in result["events"]):
                    stop.set()
                if result["status"] == "delivered":
                    result["submitted"] = driver.files(path / "delivery")
            row = manifest | result
            write(path / "trial.json", row)
            done[name] = row
            history.append(row)
            print(
                "closed",
                len(done),
                "of",
                len(cfg["order"]),
                "requests",
                sum(len(r["events"]) for r in done.values()),
                "runtime_errors",
                sum(r["status"] == "runtime_error" for r in done.values()),
                "unrun",
                sum(r["status"] == "unrun" for r in done.values()),
                flush=True,
            )

    await asyncio.gather(*(lane(m["model"]) for m in cfg["models"]))
    write(root / "closed.json", {k: digest(canonical(v)) for k, v in done.items()})


def run(root, kits, lock, archive, *, live):
    import fcntl

    if not live:
        raise ValueError("explicit --live required")
    cfg = frozen(lock, archive)
    tasks = inputs(kits, cfg)
    prior.check_provider()
    root.mkdir(mode=0o700, exist_ok=True, parents=True)
    with (root / ".lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root / "closed.json").exists():
            raise ValueError("already_closed")
        if not (root / "plan.json").exists():
            write(root / "plan.json", cfg)
        if (root / "plan.json").read_bytes() != canonical(cfg):
            raise ValueError("different_session_plan")
        asyncio.run(batch(root, cfg, tasks, request=session.send))
