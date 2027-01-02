"""Two repeatable local drills with fresh trusted host decisions. Never ship externally."""

from pathlib import Path

from ..blind.workorder import digest
from ..dispatch import archive, package
from ..revision import core
from ..transferlab.contract import need
from . import client, delivery, ledger


def policy(folder):
    home = Path(__file__).parent
    previous = folder.parent / "v66"
    need(digest((previous / "results.lock").read_bytes()) == archive.RESULTS, "archive")
    return dict(
        protocol="local-order-desk-1",
        parent=archive.RESULTS,
        program=ledger.sources(),
        modules={
            f: digest((home / f).read_bytes())
            for f in ("client.py", "study.py", "runner.py", "../__main__.py")
        },
        plan=digest((folder / "PLAN.md").read_bytes()),
        operations=ledger.LIMIT,
        image=core._read_record(previous / "measurements.json")["setup"]["image"],
    )


def refusal(reason, fn, *args):
    try:
        fn(*args)
    except ValueError as exc:
        need(str(exc) == reason, "wrong_refusal")
        return reason
    raise ValueError("expected_refusal")


def scenario(name, out, image):
    db = out / (name + ".db")
    dest = out / (name + "-copy")
    ledger.create(
        db, "both" if name == "split" else "single", "eco" if name == "reject" else "left", "allow"
    )
    trials = []
    stages = []
    blocked = {}
    rows = {}
    race = client.drill(db) if name == "left" else None

    def decide():
        trials.append(client.propose(db))

    def inspect(epoch):
        result = delivery.inspect(db, epoch, image)
        need(result["eligible"], "native_unresolved")
        with ledger.transaction(db) as s:
            payload = s["inspection"]["result"]
        code = ledger.pin(payload)
        rows[code] = payload
        stages.append(dict(epoch=epoch, result=code))
        return result["approval"]

    decide()
    if name == "cancel":
        ledger.amend(db, 1)
        blocked["resurrect"] = refusal("stale_or_closed", ledger.amend, db, 2, "scope", "both")
        blocked["inspect"] = refusal("draft_required", delivery.inspect, db, 2, image)
    else:
        approval = inspect(1)
        if name == "reject":
            delivery.reject(db, approval)
            blocked["rejected"] = refusal(
                "inspection_required", delivery.approve, db, approval, dest
            )
        else:
            if name == "split":
                ledger.amend(db, 1, "permit", "deny")
                blocked["revoked"] = refusal(
                    "inspection_required", delivery.approve, db, approval, dest
                )
                decide()
                ledger.amend(db, 2, "permit", "allow")
                decide()
                blocked["restored"] = refusal(
                    "inspection_required", delivery.approve, db, approval, dest
                )
                new = inspect(3)
                blocked["prior"] = refusal(
                    "approval_mismatch", delivery.approve, db, approval, dest
                )
                approval = new
            exported = delivery.approve(db, approval, dest)
            # approve enforces exact equality of a second, freshly measured native record.
            stages.append(dict(epoch=exported["epoch"], result=stages[-1]["result"]))
            delivery.verify(db, approval, dest)
            blocked["second"] = refusal(
                "inspection_required", delivery.approve, db, approval, out / (name + "-again")
            )
            blocked["late"] = refusal("stale_or_closed", ledger.amend, db, exported["epoch"])
            if name == "split":
                check = delivery.verify
                project = dest / "project"
                from ..comparator import assembly

                a, b = [project / k / "project" / assembly.BOM for k in ("left", "eco")]
                first, second = a.read_bytes(), b.read_bytes()
                a.write_bytes(second)
                b.write_bytes(first)
                blocked["swap"] = refusal("copy_changed", check, db, approval, dest)
                a.write_bytes(first)
                b.write_bytes(second)
                index = project / package.INDEX
                original = index.read_bytes()
                index.write_bytes((out / "left-copy" / "project" / package.INDEX).read_bytes())
                blocked["mixed"] = refusal("copy_changed", check, db, approval, dest)
                index.write_bytes(original)
                extra = project / "extra.txt"
                extra.write_text("unexpected")
                blocked["extra"] = refusal("copy_changed", check, db, approval, dest)
                extra.unlink()
                check(db, approval, dest)
    state = delivery.status(db)
    need(dest.exists() == (state["phase"] == "exported"), "unexpected_export")
    return dict(
        phase=state["phase"],
        race=race,
        trials=trials,
        epochs=state["epoch"],
        stages=stages,
        total=state["total"],
        interruptions=state["interruptions"],
        blocked=blocked,
    ), rows


def run(folder, out):
    core._fresh(out, (folder.parent,))
    out.mkdir(parents=True)
    config = policy(folder)
    need(config == core._read_record(folder / "protocol.json"), "protocol")
    core._write_record(out / "protocol.json", config)
    evidence = {}
    runs = {}
    for name in ("left", "split", "reject", "cancel"):
        result, rows = scenario(name, out, config["image"])
        evidence.update(rows)
        runs[name] = result
        core._write_record(out / (name + ".json"), result)
    need(config == policy(folder), "runtime_change")
    data = dict(policy=ledger.pin(config), runs=runs, evidence=evidence)
    core._write_record(out / "measurements.json", data)
    return data
