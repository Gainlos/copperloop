"""Hold the prior native measurements and unrelated static checks fixed."""

from collections import Counter
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..intake.cohort import sha
from ..secondread import audit, study
from ..transferlab.contract import JOBS, need
from . import retake

ABORTED = "5fdafa85b642a72e0ff695c15d55fcfa398b16faf9402ac3af7a8a390d4e5ca0"
POLICY = "d6d85b477ae763e8444ce3ede69c8999382f5b4039add8c4eeed8d6888021458"
RESULTS = "ab459afe36d146b84c3c5dcb8420d169fec8bc8d8b912c13f0953429a62d8525"
WHY = {"floating": "ground_dangling", "rail": "ground_value"}


def pinned(folder):
    old = folder.parent / "v55"
    original = (old / "protocol.json").read_bytes()
    source = (old / "extra.py.txt").read_bytes()
    need(
        digest(original) == ABORTED
        and parse(original)["modules"]["extra"] == digest(source)
        and digest((old / "PLAN.md").read_bytes()) == parse(original)["plan"],
        "incident",
    )
    need(
        source.replace(b"Decimal(match[1])", b'Decimal(match[1].decode("ascii"))')
        == Path(retake.__file__).with_name("extra.py").read_bytes(),
        "retry_scope",
    )
    good = retake.protocol(folder)
    record = parse(original)
    record["plan"] = good["plan"]
    record["modules"]["extra"] = good["modules"]["extra"]
    audit.same(record, good, "changed_reader")
    need(retake.lock(folder) == POLICY, "grounded_policy")
    return POLICY


def stable_static(value):
    checks = value["checks"]
    # The serialized dictionary uses sorted keys, but issues are appended
    # in judge.judge's execution order.
    stages = (
        "documents",
        "rules",
        "old_components_and_networks",
        "anchors",
        "existing_copper",
        "bill",
        "extensions",
        "placement",
        "connections",
        "schematic",
        "nominal",
        "endpoints",
    )
    need(set(checks) <= set(stages), "unexpected_gate")
    failed = [k for k in stages if checks.get(k, True) is not True]
    need(len(failed) == len(value["issues"]), "reason_count")
    reasons = dict(zip(failed, value["issues"], strict=True))
    return dict(
        other={
            k: v
            for k, v in value.items()
            if k not in ("checks", "status", "passed", "limits", "issues")
        },
        checks={k: v for k, v in checks.items() if k != "schematic"},
        reasons={k: v for k, v in reasons.items() if k != "schematic"},
    )


def classify(name, reader, value):
    item = name.split("/")[1]
    if item not in WHY:
        result = audit.classify(name, reader, value)
        if (
            item == "uuid_bad"
            and reader == "reader"
            and result == "correct_reject"
            and set(value["reasons"]) - {"fixture_nominal", "fixture_endpoints"}
        ):
            return "extra_reason"
        return result
    if value["decision"] == "pass":
        return "false_accept"
    if value["decision"] != "fail":
        return "unresolved"
    why = "netlist" if reader == "native" else WHY[item]
    return "correct_reject" if why in value["reasons"] else "wrong_reason"


def inspect(folder, record, historical, baseline):
    members = record["key"]
    meta = record["inputs"]
    need(
        set(record) == {"key", "records", "inputs"}
        and set(members)
        == set(historical["key"]) | {job + "/" + kind for job in JOBS for kind in WHY}
        and sha(meta["nonce"])
        and all(sha(v) for v in members.values())
        and len(set(members.values())) == len(members),
        "case_identity",
    )
    need(all(members[k] == v for k, v in historical["key"].items()), "seed_changes")
    order = study.dispatch(meta["nonce"], members)
    audit.same(
        meta,
        dict(
            policy=pinned(folder),
            image=baseline["image"],
            source=baseline["sources"],
            nonce=meta["nonce"],
            order=order,
            manifest=digest(canonical(members)),
        ),
        "retake",
    )
    previous = {(r["submitted"], r["reader"]): r["observed"] for r in historical["records"]}
    keys = {value: key for key, value in members.items()}
    result = {k: {} for k in members}
    need(len(record["records"]) == 2 * len(members), "incomplete")
    for q, (identity, reader) in zip(
        record["records"], ((x, y) for x in order for y in study.READERS), strict=True
    ):
        name = keys[identity]
        job = name.split("/")[0]
        need(
            set(q) == {"submitted", "reader", "job", "observed"}
            and (q["submitted"], q["reader"], q["job"]) == (identity, reader, job),
            "receipt",
        )
        value = q["observed"]
        if reader == "native":
            reading = audit.physical(
                job, value, baseline["cases"][job + "/participant"]["physical"]["before"]
            )
        else:
            reading = audit.independent(value)
        frozen = previous.get((identity, reader))
        unchanged = True
        if frozen is not None:
            if reader == "native":
                unchanged = canonical(frozen) == canonical(value)
            else:
                unchanged = "checks" in value and canonical(stable_static(frozen)) == canonical(
                    stable_static(value)
                )
        label = classify(name, reader, reading)
        result[name][reader] = dict(
            reading, label=label, unchanged=unchanged, receipt=digest(canonical(value))
        )
    return result


def compare(folder, a, b):
    historical = folder.parent / "v53"
    old = audit.load(historical)
    need(old["totals"]["stable"] == 24, "unstable_control")
    archive = parse((historical / "measurements.json").read_bytes())
    baseline = parse((folder.parent / "v47/measurements.json").read_bytes())
    audit.same(a["key"], b["key"], "case_drift")
    need(
        a["inputs"]["nonce"] != b["inputs"]["nonce"]
        and a["inputs"]["order"] != b["inputs"]["order"],
        "repeat_assignment",
    )
    left, right = [inspect(folder, x, archive, baseline) for x in (a, b)]
    rows = {}
    for name in sorted(left):
        readings = left[name]
        stable = canonical(readings) == canonical(right[name])
        confirmed = stable and all(
            r["unchanged"] and r["label"].startswith("correct_") for r in readings.values()
        )
        rows[name] = dict(
            confirmed=confirmed,
            readings=readings,
            stable=stable,
            repeat=None if stable else right[name],
        )
    totals = dict(
        cases=len(rows),
        old_cases=len(archive["key"]),
        additional=len(rows) - len(archive["key"]),
        equivalents=12,
        defects=20,
        orders=len(JOBS),
        projects=len(baseline["sources"]),
        confirmed=sum(row["confirmed"] for row in rows.values()),
        stable=sum(row["stable"] for row in rows.values()),
        matched_native=sum(rows[k]["readings"]["native"]["unchanged"] for k in archive["key"]),
        matched_unrelated=sum(rows[k]["readings"]["reader"]["unchanged"] for k in archive["key"]),
        by_reader={
            r: dict(
                Counter(
                    v["readings"][r]["label"] if v["stable"] else "disputed" for v in rows.values()
                )
            )
            for r in study.READERS
        },
        pending=[k for k, v in rows.items() if not v["confirmed"]],
        calibrated=all(v["confirmed"] for v in rows.values()),
        aborted_dispatch=dict(scheduled=32, launched=0, reason="coordinate_decode"),
        holdouts=0,
        model_calls=0,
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
        "frozen_result",
    )
    result = compare(folder, parse(files["measurements.json"]), parse(files["repeat.json"]))
    need(canonical(result) == files["summary.json"], "recheck_drift")
    return result
