"""Rebuild each delivered package and regrade all distinct stored native outcomes."""

import json

from ..blind.workorder import canonical
from ..comparator import review
from ..dispatch import contract, package
from ..dispatch import study as selection
from ..engineering.review import fingerprint
from ..revision import core
from ..transferlab.contract import need
from . import ledger, study

POLICY = "de65aa807120b4773e4631829cf16a5dc93b85d1718806257e06ccd47d227d82"
RESULTS = "252385393262814e3cb3b9a0784f84e2e17e660c6d96051523de8d1f1577bb3b"
RACE = dict(
    processes=3,
    contenders=2,
    conflicts=1,
    exact_replays=2,
    recorded=True,
    collision=True,
    host_only=True,
    spent=2,
    receipts=2,
    permit=False,
)
COUNTS = {
    "left": [("left", 2, 4)],
    "split": [("split", 6, 6), ("review", 2, 2), ("split", 2, 2)],
    "reject": [("eco", 4, 4)],
    "cancel": [("left", 4, 4)],
}
CLOSED = "stale_or_closed"
ABSENT = "inspection_required"
CHANGED = "copy_changed"
SINGLE = dict(second=ABSENT, late=CLOSED)
REFUSALS = {
    "left": SINGLE,
    "split": dict(
        **SINGLE,
        revoked=ABSENT,
        restored=ABSENT,
        prior="approval_mismatch",
        swap=CHANGED,
        mixed=CHANGED,
        extra=CHANGED,
    ),
    "reject": dict(rejected=ABSENT),
    "cancel": dict(resurrect=CLOSED, inspect="draft_required"),
}
STAGES = {"left": [1, 1], "split": [1, 3, 3], "reject": [1], "cancel": []}


def pinned(folder):
    config = study.policy(folder)
    need(
        ledger.pin(config) == POLICY and config == core._read_record(folder / "protocol.json"),
        "protocol",
    )
    return config


def audit(data, config):
    need(ledger.pin(config) == POLICY, "runtime")
    catalog = selection.catalog()
    expected = {}
    evidence = {}
    stages = 0
    jobs = 0
    for name, choices in COUNTS.items():
        runs = []
        for action, writes, spent in choices:
            runs.append(
                dict(
                    action=action,
                    status="ok",
                    writes=writes,
                    spent=spent,
                    phase="review" if action == "review" else "draft",
                )
            )
        history = []
        if STAGES[name]:
            tags = contract.STATIONS if name == "split" else ("left" if name == "left" else "eco",)
            designs = [dict(station=t, design=catalog[t]["design"]) for t in tags]
            bundle = package.emit(designs)
            key = data["runs"][name]["stages"][0]["result"]
            stored = data["evidence"][key]
            need(ledger.pin(stored) == key, "native_binding")

            links, projects = selection.unpack(bundle)
            labels = {
                k["station"]: k["part_number"]
                for k in json.loads(bundle[package.INDEX])["assemblies"]
            }
            stations = {}
            records = {}
            for t in tags:
                pin = links[t]
                rec = stored["records"][pin]
                review.grade("eco,left", projects[pin], rec)
                other = next(k for k in contract.STATIONS if k != t)
                check = rec["responses"]
                need(
                    check[t]["status"] == "pass" and check[other]["status"] == "functional_failure",
                    "swap",
                )
                records[pin] = rec
                stations[t] = dict(
                    submitted=pin,
                    part_number=labels[t],
                    status="pass",
                    swapped="functional_failure",
                )
            replay = dict(
                eligible=True,
                package_sha256=fingerprint(bundle),
                image=config["image"],
                records=records,
                stations=stations,
            )
            need(ledger.pin(replay) == key, "acceptance")
            evidence[key] = replay
            history = [dict(epoch=i, result=key) for i in STAGES[name]]
            stages += len(history)
            jobs += len(history) * len(tags)
        expected[name] = dict(
            phase={"reject": "rejected", "cancel": "withdrawn"}.get(name, "exported"),
            trials=runs,
            epochs={"split": 3, "cancel": 2}.get(name, 1),
            interruptions=3 if name == "split" else 0,
            total=sum(k["spent"] for k in runs),
            race=RACE if name == "left" else None,
            stages=history,
            blocked=REFUSALS[name],
        )
    need(
        canonical(data) == canonical(dict(policy=POLICY, runs=expected, evidence=evidence)),
        "drill_outcome",
    )
    return dict(
        orders=len(expected),
        draft_cycles=sum(map(len, COUNTS.values())),
        submitted_operations=sum(r["total"] for r in expected.values()),
        packages=len(evidence),
        exported=sum(r["phase"] == "exported" for r in expected.values()),
        blocked_checks=sum(map(len, REFUSALS.values())),
        native_passes=stages,
        projects_checked=jobs,
        load_checks=jobs * 2,
        distinct_projects=len(contract.STATIONS),
        model_runs=0,
    )


def load(folder):
    config = pinned(folder)
    lock = core._read_record(folder / "results.lock")
    need(
        ledger.pin(lock) == RESULTS and set(lock) == {"measurements.json", "repeat.json"},
        "archive_lock",
    )
    rows = [core._read_record(folder / p) for p in lock]
    need(
        all(ledger.pin(row) == lock[p] for row, p in zip(rows, lock, strict=True))
        and canonical(rows[0]) == canonical(rows[1]),
        "archive_changed",
    )
    return audit(rows[0], config), rows[0]


def command(args):
    config = pinned(args.db)
    if args.action == "drill":
        return audit(study.run(args.db, args.out), config)
    result, data = load(args.db)
    if args.action == "report":
        from .dashboard import render

        core._fresh(args.out, (args.db.parent,))
        need(".." not in args.out.parts, "output")
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(render(result, data))
    return result
