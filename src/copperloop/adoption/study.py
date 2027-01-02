"""Exercise decisions only inside new development copies with scripted test choices."""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..reprobe import archive
from ..revision import core
from ..transferlab import complete, isolation
from ..transferlab.contract import need
from . import inspection as check
from . import transaction as tx

CASES = {
    "retain": ("PWR05-pull-0", "guarded"),
    "timing": ("CTL01-pull-1", "guarded"),
    "resistors": ("PWR05-pull-2", "guarded"),
    "combined": ("PWR10-cc-3", "guarded"),
    "decline": ("CTL01-cc-1", "guarded"),
    "expire": ("PWR05-pull-1", "guarded"),
    "infeasible": ("CTL01-pull-4", "fixed"),
    "overedit": ("PWR05-pull-0", "fixed"),
    "cross_ticket": ("CTL01-pull-1", "guarded"),
    "other_channel": ("PWR10-cc-3", "guarded"),
    "later_program": ("PWR05-pull-1", "guarded"),
    "wrong_receipt": ("CTL01-cc-1", "guarded"),
}


def policy(folder):
    older = folder.parent / "v64"
    archive.retained(older)
    home = Path(__file__).parent
    names = (
        "inspection",
        "transaction",
        "study",
        "../revision/core",
        "../reprobe/archive",
        "../reprobe/verification",
        "../engineering/review",
    )
    return dict(
        schema="copperloop-adoption-1",
        base=archive.RESULTS,
        cases=CASES,
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={k: digest((home / (k + ".py")).read_bytes()) for k in names},
    )


def lock(folder):
    raw = canonical(policy(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "adoption_policy")
    return digest(raw)


def change(name, ticket, candidate):
    if name == "cross_ticket":
        files, schedule = check.unpack(ticket.key, ticket.order, candidate)
        return check.pack("CTL01-pull-3", ticket.order, files, schedule)
    if name == "other_channel":
        job = ticket.order["job"]
        wrong = ticket.source.plans[job].copy()
        wrong[0] = wrong[0] | dict(series_k=180, shunt_k=820)
        files = complete.compile_files(ticket.base, job, wrong)
        return check.pack(ticket.key, ticket.order, files, ticket.order["initial"])
    return candidate


def compact(receipt, folder, before, after):
    restored = review.files(folder)
    need(restored == {"original": before, "candidate": after}[receipt["selected"]], "export_bytes")
    need(receipt["export_sha256"] == review.fingerprint(restored), "export_hash")
    return {k: receipt[k] for k in ("status", "selected", "export_sha256")}


def exercise(name, catalog, image, area):
    task, arm = CASES[name]
    ticket = catalog.ticket(task)
    _, after = ticket.propose(arm)
    need(after is not None, "unplanned_review")
    before = ticket.before
    after = change(name, ticket, after)
    guards = (area / "before", area / "after", catalog.cache)
    for folder, bundle in zip(guards[:2], (before, after), strict=True):
        core._write_snapshot(folder, bundle)
    run = area / "session"
    out = area / "export"
    receipt = dict(
        order=task,
        arm=arm,
        original=review.fingerprint(before),
        candidate=review.fingerprint(after),
        native=[],
        phase="stage",
    )

    def verify(a, b):
        def store(record):
            n = len(receipt["native"])
            core._write_record(area / f"native-{n}.json", record)
            receipt["native"].append(digest(canonical(record)))

        return ticket.verify(image, a, b, sink=store)

    def live():
        return [review.files(root) for root in guards[:2]]

    try:
        draft = tx.stage(
            task, *live(), verify, run, ttl_seconds=1 if name == "expire" else 900, protected=guards
        )
        core._write_record(area / "stage.json", draft)
        receipt["stage"] = {k: draft[k] for k in ("status", "changes", "evidence", "blockers")}
        approval = draft["approval_sha256"]
        if not approval:
            return receipt
        receipt["phase"] = "decision"
        live_pair = live()
        if name == "later_program":
            # A different, valid whole package (the baseline) at decision time.
            need(
                live_pair[0].keys() == live_pair[1].keys()
                and all(
                    live_pair[0][p] == live_pair[1][p] for p in live_pair[0] if p != check.CONFIG
                ),
                "timing_only",
            )
            alternate = area / "later"
            core._write_snapshot(alternate, live_pair[0])
            live_pair[1] = review.files(alternate)
        if name == "wrong_receipt":
            approval = ("1" if approval[0] == "0" else "0") + approval[1:]
        if name == "expire" and draft["expires"] > core._now():
            time.sleep(1.1)
        action = "reject" if name == "decline" else "approve"
        result = tx.decide(
            task, *live_pair, verify, run, out, action=action, approval=approval, protected=guards
        )
        receipt["decision"] = compact(result, out, before, after)
        if result["status"] == "adopted":
            receipt["phase"] = "restore"
            dest = area / "restored"
            result = tx.revert(run, dest, approval=approval, protected=(*guards, out))
            receipt["restore"] = compact(result, dest, before, after)
            need(review.files(out) == after, "changed_export")
    except tx.TransactionError as exc:
        receipt.update(issue=str(exc), export_present=out.exists())
    finally:
        need(live() == [before, after], "changed_inputs")
    return receipt


def run(folder, cache, image, out):
    core._fresh(out, (folder.parent, cache))
    need(".." not in out.parts, "invalid_destination")
    policy_hash = lock(folder)
    catalog = check.Catalog.read(folder, cache, policy_hash)
    image = isolation.resolve(image)
    need(image == catalog.previous["image"], "native_image")
    out.mkdir(parents=True)
    core._write_record(out / "setup.json", dict(policy=policy_hash, image=image))

    def one(name):
        area = out / name
        record = exercise(name, catalog, image, area)
        core._write_record(area / "result.json", record)
        print(
            name,
            record.get("issue") or record.get("decision", record.get("stage", {})).get("status"),
            len(record["native"]),
            flush=True,
        )
        return name, record

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(pool.map(one, CASES))
    data = dict(policy=policy_hash, image=image, results=results)
    core._write_record(out / "measurements.json", data)
    return data
