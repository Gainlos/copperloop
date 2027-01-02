"""Validate an archived host exercise and independently identify the three file sets."""

from collections import Counter
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..extension import audit, controls, package
from ..intake.cohort import sha
from ..revision import core
from . import host, ledger, probe, rehearsal, tools
from .tools import need

RESULTS = "88b5497adeb67498d6bd12e6d1b8b1fb6cf4b8870af3491c7063bdb2e4290a40"
POLICY = "ff7fe3c3713eedfffe5f8cbba60b6fb5c95d31773dff82d7c7b581357b407d89"


def hashed(data):
    return digest(canonical(data))


def original_grade(official, key):
    r = official["cases"][key]
    return dict(sha256=hashed(r), status=r["status"], submitted=r["submitted"])


def events(key):
    initial, phases = rehearsal.phases(key)
    # Recompute all circuit decisions. Geometry queries require original source bytes and
    # remain attested by the recorded transcript and an independently retained session head.
    design = initial
    rev = 0
    calls = []
    latest = None
    for phase in phases:
        for tool, args in phase:
            outcome = None
            passed = True
            if args.get("revision", rev) != rev:
                passed = False
                outcome = "stale_revision"
            elif tool == "edit":
                for part in design["parts"]:
                    part["value"] = args["values"].get(part["ref"], part["value"])
                rev += 1
            elif tool == "propose":
                design = args["design"]
                rev += 1
            elif tool == "self_test":
                report = probe.run(design, args["plan"])
                outcome = report["status"]
                latest = dict(
                    status=outcome,
                    passed=report["passed"],
                    coverage=report["coverage"],
                    design_sha256=hashed(design),
                    report_sha256=hashed(report),
                )
            calls.append(dict(tool=tool, ok=passed, revision=rev, outcome=outcome))
    need(
        len(calls) <= tools.MAX and design == controls.drawings()[rehearsal.EXPECTED[key][0]],
        "script_binding",
    )
    return calls, latest


def inspect_review(key, record, official):
    name, terminal = rehearsal.EXPECTED[key]
    original_key = "unchanged" if key == "create" else "nominal"
    old = controls.drawings().get(original_key)
    design = controls.drawings()[name]
    item = record["review"]
    seen = official["cases"][name]
    original = official["cases"][original_key]
    need(
        record["approval"] == hashed(item)
        and item["protocol"] == core.PROTOCOL
        and item["task"] == host.TASK
        and item["policy"] == hashed(ledger.code()),
        "approval_binding",
    )
    need(
        hashed(item["original"]) == original["submitted"]
        and hashed(item["candidate"]) == seen["submitted"],
        "snapshot_identity",
    )
    actions, latest = events(key)
    need(record["events"] == actions, "event_history")
    heads = record["heads"]
    need(len(set(heads)) == len(heads) == 3 and all(sha(x) for x in heads), "session_heads")
    expected = dict(
        session=heads[-1],
        trial=audit.PROTOCOL,
        image=official["image"],
        host=digest(Path(host.__file__).read_bytes()),
        source=official["source"],
        calls=len(actions),
        latest_test=latest,
        revision=1,
        official_grade=False,
    )
    need(canonical(expected) == canonical(item["context"]), "review_scope")
    env = item["envelope"]
    need(
        set(env) == {"created", "expires", "nonce"}
        and type(env["created"]) is int
        and type(env["expires"]) is int
        and env["expires"] - env["created"] == (1 if key == "timeout" else 900)
        and len(env["nonce"]) == 32,
        "review_window",
    )
    before = dict(
        status="issues",
        electrical=probe.run(old, probe.standard()) if old else None,
        native_checked=False,
        port_present=old is not None,
    )
    need(canonical(item["before"]) == canonical(before), "original_probe")
    checks = probe.run(design, probe.standard())
    copper = seen["status"] == "physical_failure"
    status = "issues" if copper or not checks["passed"] else "clean"
    physical = dict(
        status="physical_failure" if copper else "physical_only",
        receipt=seen["receipt"],
        physical=seen["physical"],
    )
    after = dict(status=status, physical=physical, electrical=checks)
    need(canonical(item["after"]) == canonical(after), "public_preflight")
    changes = host.diff(
        item["original"],
        item["candidate"] | {package.ORDER: package.bom(design["parts"])},
        old,
        design,
    )
    need(changes == item["changes"], "review_changes")
    blockers = []
    if not latest["passed"]:
        blockers.append("complete_self_test_required")
    if status != "clean":
        blockers.append("candidate_issues")
    need(
        item["blockers"] == sorted(blockers) and (terminal == "blocked") == bool(blockers),
        "decision_blockers",
    )
    return original_key


def inspect_case(key, record, official):
    name, terminal = rehearsal.EXPECTED[key]
    need(
        set(record)
        == {"terminal", "events", "heads", "review", "approval", "decision", "reversion", "grades"}
        and record["terminal"] == terminal,
        "script_result",
    )
    initial = inspect_review(key, record, official)
    adopted = terminal == "adopted"
    selected = name if adopted else initial
    expected = dict(submitted=original_grade(official, name))
    env = record["review"]["envelope"]
    receipt = dict(task=host.TASK, approval_sha256=record["approval"])
    decision = record["decision"]
    if terminal == "stale_draft":
        need(decision is None, "unexpected_delivery")
    else:
        expected["delivered"] = original_grade(official, selected)
        t = decision["decided"]
        need(
            type(t) is int
            and t >= env["created"]
            and (t >= env["expires"]) == (terminal == "expired"),
            "decision_time",
        )
        need(
            decision
            == dict(
                receipt,
                status=terminal,
                selected="candidate" if adopted else "original",
                decided=t,
                export_sha256=expected["delivered"]["submitted"],
            ),
            "decision_receipt",
        )
    restored = record["reversion"]
    if adopted:
        expected["restored"] = original_grade(official, initial)
        t = restored["reverted"]
        need(
            type(t) is int
            and t >= decision["decided"]
            and restored
            == dict(
                receipt,
                status="reverted",
                selected="original",
                reverted=t,
                export_sha256=expected["restored"]["submitted"],
            ),
            "restore_receipt",
        )
    else:
        need(restored is None, "unexpected_restore")
    need(expected == record["grades"], "export_grade")
    return dict(
        action=terminal,
        calls=len(record["events"]),
        self_test=record["review"]["context"]["latest_test"]["status"],
        physical=record["review"]["after"]["physical"]["status"],
        grades={k: v["status"] for k, v in expected.items()},
    )


def inspect(folder, data):
    need(rehearsal.lock(folder) == data["policy"] == POLICY, "protocol_drift")
    _, official = audit.load(folder.parent / "v42")
    need(
        data["image"] == official["image"] and data["cases"].keys() == rehearsal.EXPECTED.keys(),
        "exercise_roster",
    )
    rows = {key: inspect_case(key, record, official) for key, record in data["cases"].items()}
    return dict(
        cases=rows,
        totals=dict(
            exercises=len(rows),
            model_calls=0,
            actions=dict(Counter(row["action"] for row in rows.values())),
            calls=sum(row["calls"] for row in rows.values()),
            matches=sum(len(row["grades"]) for row in rows.values()),
            restored=sum("restored" in row["grades"] for row in rows.values()),
            submissions_passed=sum(row["grades"]["submitted"] == "pass" for row in rows.values()),
        ),
    )


def load(folder):
    files = {
        p: (folder / p).read_bytes() for p in ("protocol.json", "measurements.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({p: digest(b) for p, b in files.items()}),
        "rehearsal_archive",
    )
    result = inspect(folder, parse(files["measurements.json"]))
    need(canonical(result) == files["summary.json"], "rehearsal_summary")
    return result["totals"]
