"""Bind the repeated static observations to existing native evidence."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..concordance import recheck
from ..intake.cohort import sha
from ..secondread import audit as original
from ..secondread.study import dispatch
from ..transferlab.contract import need
from . import study

POLICY = "22c19b514468e487279ccf25206ba7bbe62db00abd9effdaf6b236449847b41c"
RESULTS = "e24af993149ec288c74d11c4cc2499430a9eedd4a1e17c89bbbfc31ca551a9fd"


def pinned(folder):
    need(study.lock(folder) == POLICY, "anchoring_policy")
    return POLICY


def inspect(folder, frame, old):
    need(set(frame) == {"inputs", "records"} and sha(frame["inputs"]["nonce"]), "inputs")
    nonce = frame["inputs"]["nonce"]
    key = old["key"]
    mapping = {v: k for k, v in key.items()}
    order = dispatch(nonce, key)
    original.same(
        frame["inputs"],
        dict(old["inputs"], nonce=nonce, order=order, policy=pinned(folder)),
        "assignment",
    )
    earlier = {r["submitted"]: r["observed"] for r in old["records"] if r["reader"] == "reader"}
    need(len(frame["records"]) == len(order), "missing_case")
    readings = {}
    for row, identity in zip(frame["records"], order, strict=True):
        name = mapping[identity]
        need(
            set(row) == {"submitted", "job", "observed"}
            and row["submitted"] == identity
            and row["job"] == name.split("/")[0],
            "reading",
        )
        observed = row["observed"]
        decision = original.independent(observed)
        same = "checks" in observed and canonical(
            recheck.stable_static(earlier[identity])
        ) == canonical(recheck.stable_static(observed))
        readings[name] = dict(
            decision,
            unchanged=same,
            label=recheck.classify(name, "reader", decision),
            receipt=digest(canonical(observed)),
        )
    return readings


def compare(folder, a, b):
    prior = folder.parent / "v56"
    old = recheck.load(prior)
    archive = parse((prior / "measurements.json").read_bytes())
    need(
        a["inputs"]["nonce"] != b["inputs"]["nonce"]
        and a["inputs"]["order"] != b["inputs"]["order"],
        "repeated_batch",
    )
    left, right = [inspect(folder, d, archive) for d in (a, b)]
    rows = {}
    for name in sorted(left):
        earlier = old["rows"][name]
        before = earlier["readings"]["reader"]
        primary = earlier["readings"]["native"]
        stable = canonical(left[name]) == canonical(right[name])
        value = left[name]
        confirmed = (
            stable
            and earlier["stable"]
            and primary["unchanged"]
            and primary["label"].startswith("correct_")
            and primary["label"] == value["label"]
            and value["unchanged"]
        )
        rows[name] = dict(
            stable=stable,
            confirmed=confirmed,
            before=before["label"],
            native=primary["label"],
            current=value,
            repeat=None if stable else right[name],
        )
    totals = dict(
        cases=len(rows),
        projects=old["totals"]["projects"],
        orders=old["totals"]["orders"],
        confirmed=sum(row["confirmed"] for row in rows.values()),
        prior_confirmed=old["totals"]["confirmed"],
        equivalents=old["totals"]["equivalents"],
        defects=old["totals"]["defects"],
        stable=sum(row["stable"] for row in rows.values()),
        unchanged_other_checks=sum(row["current"]["unchanged"] for row in rows.values()),
        by_result=dict(
            Counter(
                row["current"]["label"] if row["stable"] else "disputed" for row in rows.values()
            )
        ),
        regressions=[
            k for k, v in rows.items() if old["rows"][k]["confirmed"] and not v["confirmed"]
        ],
        pending=[k for k, v in rows.items() if not v["confirmed"]],
        calibrated=all(v["confirmed"] for v in rows.values()),
        model_calls=0,
        holdouts=0,
        fresh_native=0,
    )
    return dict(totals=totals, rows=rows)


def load(folder):
    files = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in files.items()}),
        "contact_lock",
    )
    report = compare(folder, parse(files["measurements.json"]), parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "contact_summary")
    return report
