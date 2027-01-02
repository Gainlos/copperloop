"""Transport checks are separate from historical end-to-end controls."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..revision import core
from ..transferlab.contract import need
from . import handoff, receipts, study

POLICY = "85d2bb185cae609f5746507f46ef70585cdf6fdfd763a5f96dbff54d9d49d7e9"
RESULTS = "441592582c88f772f1c8f4df4d261d9af82ace13205e32d8c653fd8cc5360370"


def source(folder):
    need(study.lock(folder) == POLICY, "protocol")
    data, digests = receipts.bound(folder.parent / "external")
    p = parse((folder / "protocol.json").read_bytes())
    need(
        p["external"] == digests
        and digest(canonical(data)) == p["ledger"]
        and digest(canonical(p)) == POLICY,
        "public_evidence",
    )
    return data


def validate(ledger, record):
    need(record.keys() == {"policy", "image", "results"} and record["policy"] == POLICY, "header")
    receipts._id(record["image"], "sha256:")
    need(record["results"].keys() == ledger["tasks"].keys(), "marker_coverage")
    for task, row in record["results"].items():
        if row["status"] == "unresolved":
            need(
                row.keys() == {"status", "issue"}
                and type(row["issue"]) is str
                and row["issue"].isidentifier()
                and len(row["issue"]) <= 48,
                "transport_failure",
            )
        else:
            need(
                row.keys() == {"status", "receipt"} and row["status"] == "confirmed",
                "transport_entry",
            )
            handoff.verify(record["image"], task, ledger["tasks"][task]["target"], row["receipt"])


def compare(folder, a, b):
    ledger = source(folder)
    for record in (a, b):
        validate(ledger, record)
    need(a["image"] == b["image"], "runtime_changed")
    transport = {}
    for task, original in ledger["tasks"].items():
        left, right = (r["results"][task] for r in (a, b))
        status = left["status"] if canonical(left) == canonical(right) else "disputed"
        transport[task] = dict(
            status=status, target=original["target"], first=left["status"], second=right["status"]
        )
    tasks = list(ledger["tasks"].values())
    uid = [t for t in tasks if t["observations"]["declared_root"]]
    kernel = [t for t in tasks if t["observations"]["landlock"] is not None]
    metrics = dict(
        historical=ledger["totals"],
        by_category=ledger["by_category"],
        by_path=ledger["by_path"],
        root=dict(
            declared=len(uid),
            paired=sum(t["calibrated"] for t in uid),
            explicit_requirement=sum(t["observations"]["verifier_uid_zero_required"] for t in uid),
        ),
        landlock_38=dict(observed=len(kernel), paired=sum(t["calibrated"] for t in kernel)),
        marker_status=dict(Counter(r["status"] for r in transport.values())),
        transfers_per_batch=[len(r["results"]) for r in (a, b)],
        fresh_transfers=0,
        fresh_official=0,
        model_calls=0,
        complete=all(r["status"] == "confirmed" for r in transport.values()),
    )
    return dict(totals=metrics, transport=transport, ledger=ledger)


def load(folder):
    raw = {
        name: (folder / name).read_bytes()
        for name in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    pins = (folder / "results.lock").read_bytes()
    need(
        digest(pins) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == pins,
        "results_lock",
    )
    report = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(report) == raw["summary.json"], "audit_totals")
    return report


def batch(folder, out, guest):
    ledger = source(folder)
    result = study.run(folder, guest, out)
    validate(ledger, result)
    return dict(
        fresh_transfers=len(result["results"]),
        states=dict(Counter(r["status"] for r in result["results"].values())),
        complete=all(r["status"] == "confirmed" for r in result["results"].values()),
        fresh_official=0,
    )


def paired(folder, runs):
    need(runs[0].resolve() != runs[1].resolve(), "distinct_folders")
    return compare(folder, *(core._read_record(p / "markers.json") for p in runs))["totals"]
