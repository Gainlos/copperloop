"""Pair every delivered v34/v35 case, without issuing tasks or changing old results."""

from collections import Counter
from pathlib import Path

from ..blind import grade, vault
from ..blind.workorder import canonical, digest, parse
from ..blind_study import driver, verify
from ..blind_study import report as prior
from ..blind_study.admission import write
from ..blind_study.report import require
from ..budget_study import diagnostic, report, score, study
from . import controls, decision


def lock_path(archive):
    return archive.parent / "v33/lock.json"


def contract(archive):
    root = Path(__file__).parent
    return dict(
        protocol="copperloop-paired-audit-1",
        plan=digest((archive / "PLAN.md").read_bytes()),
        original=vault._protocol_id(),
        sources={
            p.name: digest(p.read_bytes()) for p in [*root.glob("*.py"), Path(diagnostic.__file__)]
        },
        archives={
            version: digest((archive.parent / version / "summary.json").read_bytes())
            for version in ("v34", "v35")
        },
    )


def roster(archive):
    lock = lock_path(archive)
    cfg = contract(archive)
    require((archive / "lock.json").read_bytes() == canonical(cfg), "audit_lock")
    require(parse(lock.read_bytes())["implementation"] == cfg["original"], "original_lock")
    older = prior.load(archive.parent / "v34", lock)
    newer = report.load(lock, archive.parent / "v35")
    rows = [
        r for study in (older, newer) for r in study["trials"] if r["participant"] == "delivered"
    ]
    require(
        len(rows) == 71
        and len({r["id"] for r in rows}) == 71
        and sum(bool(r["config"]) for r in rows) == 59,
        "audit_count",
    )
    return rows


def verify_sources(archive, first, second):
    # Replay preview receipts in the original numerical environment. Read only
    # reserved session files, never reference solutions or model messages.
    rows = roster(archive)
    lock = lock_path(archive)
    before = verify.closed(
        first, *driver.inputs(first, lock, archive.parent / "v34/registration.json")
    )
    cfg = study.frozen(lock, archive.parent / "v35")
    tasks = study.inputs(first / "kits", cfg)
    after = score.closed(second, cfg, tasks)
    for batch, base, version in ((before, first, "v34"), (after, second, "v35")):
        public = parse((archive.parent / version / "summary.json").read_bytes())
        require(
            digest((base / "closed.json").read_bytes()) == public["closure"], "closure_mismatch"
        )
        for original, published in zip(batch, public["trials"], strict=True):
            stripped = {k: v for k, v in published.items() if k not in {"participant", "native"}}
            stripped["status"] = published["participant"]
            require(canonical(original) == canonical(stripped), "trial_drift")
    return rows, tasks


def identity(row):
    return dict(
        id=row["id"],
        kind="model" if row["config"] else "baseline",
        product=row["product"],
        delivery=digest(canonical(row["submitted"])),
        original=row["status"],
        native=digest(canonical(row["native"])),
    )


def aggregate(rows):
    return {
        name: dict(
            Counter(
                f"{r['original']}->{r['shadow']}"
                for r in rows
                if r["kind"] == kind and r["id"].startswith(prefix)
            )
        )
        for name, kind, prefix in (
            ("v34", "model", "s"),
            ("v35", "model", "b"),
            ("controls", "baseline", "s"),
        )
    }


def validate(archive, data):
    rows = roster(archive)
    require(
        set(data) == {"policy", "engines", "pairs", "transitions", "controls", "confusion"},
        "fields",
    )
    probes = {
        e["id"]: e["diagnostic"]["checks"]
        for f in ("audit", "legacy")
        for e in parse((archive.parent / "v35" / f"{f}.json").read_bytes())["items"]
    }
    require(data["policy"] == digest(canonical(contract(archive))), "policy")
    require(data["engines"] == rows[0]["native"]["engines"], "engines")
    for row, item in zip(rows, data["pairs"], strict=True):
        expected = identity(row)
        require(
            item.keys() == expected.keys() | {"shadow", "reason", "outside", "points"}
            and all(item[k] == v for k, v in expected.items()),
            "pair_identity",
        )
        status = row["status"]
        n = item["points"]
        outside = item["outside"]
        shadow = item["shadow"]
        require(type(n) is int and n >= 0, "points")
        if status in decision.PRESERVE:
            require(item == expected | decision.decision(status, "frozen_gate"), "preserved_gate")
        elif shadow == "unresolved":
            require(n == 0 and outside is None and item["reason"] in decision.ABSTAIN, "abstention")
        else:
            require(
                n > 0
                and type(outside) is int
                and 0 <= outside <= n
                and shadow == ("electrical_failure" if outside else "pass"),
                "probe_conclusion",
            )
            if status == "runtime_error":
                require(
                    item["reason"] == "floating_confirmed"
                    and len(probes[row["id"]]) == 2
                    and all(
                        p["clean"]
                        and p["points"] == n
                        and p["outside"] == outside
                        and not p["crossings"]
                        for p in probes[row["id"]]
                    ),
                    "diagnostic_check",
                )
            else:
                require(
                    item
                    == expected
                    | decision.decision(
                        status,
                        "independent_agreement",
                        row["native"]["observations"],
                        row["native"]["outside"],
                    ),
                    "native_drift",
                )
    require(data["transitions"] == aggregate(data["pairs"]), "transitions")
    for control in data["controls"]:
        require(
            set(control) == {"key", "label", "original", "shadow", "reason", "points", "outside"}
            and control["original"] in decision.SCORED | {"runtime_error"}
            and control["reason"]
            in decision.ABSTAIN | {"independent_agreement", "floating_confirmed"}
            and type(control["points"]) is int
            and (control["outside"] is None or type(control["outside"]) is int),
            "control_fields",
        )
    require(data["confusion"] == controls.confusion(data["controls"]), "control_counts")
    require(all(r["label"] == r["shadow"] for r in data["controls"]), "control_error")
    return data


def run(archive, first, second, out):
    rows, tasks = verify_sources(archive, first, second)
    out.mkdir(parents=True, mode=0o700, exist_ok=False)
    engines = grade.engines()
    checks = controls.run()
    require(all(r["label"] == r["shadow"] for r in checks), "control_error")
    pairs = []
    for row in rows:
        key = row["id"]
        source = (first / "sessions" if key.startswith("s") else second) / key / "delivery"
        require(driver.files(source) == row["submitted"], "delivery_drift")
        task = tasks[row["product"]]
        record = grade.grade(task, source, out / key)
        require(
            record.get("submitted") == row["submitted"]
            and record["kit"] == row["kit"]
            and canonical(verify.verdict(record)) == canonical(row["native"]),
            f"frozen_grade_drift_{key}",
        )
        pairs.append(identity(row) | decision.evaluate(task, record, out / key))
    data = dict(
        policy=digest(canonical(contract(archive))),
        engines=engines,
        pairs=pairs,
        transitions=aggregate(pairs),
        controls=checks,
        confusion=controls.confusion(checks),
    )
    validate(archive, data)
    write(out / "summary.json", data)
    return data


def check(archive):
    raw = (archive / "summary.json").read_bytes()
    require(
        (archive / "replay.json").read_bytes()
        == canonical({"native_summaries": [digest(raw)] * 2}),
        "audit_digest",
    )
    return validate(archive, parse(raw))
