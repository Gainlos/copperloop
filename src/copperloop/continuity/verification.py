"""Rebuild every logical response and checkpoint from the public calibration plan."""

import re
from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..extension import audit, controls
from ..studio import probe, tools
from ..studio.tools import need
from . import exercise, journal, process
from .client import Client

POLICY = "3b0bb758593c70d333d4bb3cfe6e5278e25b26fb95afc1186210d49593f8fadf"
RESULTS = "11fad1273661c15a339792aa51512dba69ff8bde42dd3f44cbe20000da5edbf5"


def expected(key):
    seed = controls.drawings()["nominal"]
    design = controls.lowpass()
    identity = tools.fingerprint(design)
    test = probe.run(design, probe.standard())
    latest = dict(
        status=test["status"],
        passed=test["passed"],
        coverage=test["coverage"],
        design_sha256=identity,
        report_sha256=digest(canonical(test)),
    )
    return dict(
        read=dict(design=seed, design_sha256=tools.fingerprint(seed), latest_test=None),
        change=dict(design_sha256=identity, self_test_required=True),
        test=test,
        close=dict(
            design_sha256=identity,
            latest_test=None if key == "missing_test" else latest,
            approved=False,
        ),
    )


def state(head, count, revision, closed=False):
    return dict(
        committed=count,
        head=head,
        remaining=32 - count,
        revision=revision,
        state="submitted" if closed else "editing",
    )


def pin(client):
    return digest(canonical(client.snapshot()))


def check(key, record, reference):
    target, moments = exercise.CASES[key]
    session = record["session"]
    client = Client(session)
    observed = state(session, 0, 0)
    events = []
    diagnostics = dict(bad_type={"rejected": "edit.revision.expected_integer"})
    results = expected(key)
    stop = key == "limit"
    for seq, (op, tool, args) in enumerate(exercise.steps(key), 1):
        request = client.prepare(op, tool, args)
        outcome = dict(
            ok=op != "stale",
            revision=int(op != "read"),
            remaining=32 - seq,
            state="submitted" if op == "close" else "editing",
        )
        if op == "stale":
            outcome["error"] = "stale_revision"
        else:
            outcome["result"] = results[op]
        reply = journal.issue(request, seq, outcome)
        advanced = state(reply["head"], seq, int(op != "read"), op == "close")
        if op == target:
            for moment in moments:
                probe_request = client.send()
                if moment == "after":
                    observed = advanced
                events.append(
                    dict(
                        request=probe_request,
                        pin=pin(client),
                        loss=moment,
                        exit_code=process.CODES[moment],
                        observed=observed,
                    )
                )
                client = Client.restore(client.snapshot(), pin(client))
            if stop:
                break
        sent = client.send()
        before = pin(client)
        client.accept(reply)
        events.append(dict(request=sent, pin=before, reply=reply, accepted=pin(client)))
        observed = advanced
        if op == "change":
            diagnostics.update(
                conflict=dict(error="operation_conflict"), stale=dict(error="stale_head")
            )
    need(canonical(events) == canonical(record["events"]), "exchange_mismatch")
    need(canonical(diagnostics) == canonical(record["diagnostics"]), "probe_mismatch")
    need(canonical(observed) == canonical(record["final"]), "unverified_head")
    base = dict(
        acknowledged=client.sequence,
        attempts=client.attempts,
        last_known=client.head,
        session=session,
        events=events,
        diagnostics=diagnostics,
        final=observed,
        terminal="manual_reconciliation" if stop else "submitted",
    )
    if not stop:
        projection = record["review"]["projection"]
        studio_head = projection["studio_head"]
        need(
            re.fullmatch("[0-9a-f]{64}", studio_head) and studio_head != client.head,
            "projection_head",
        )
        blocked = key == "missing_test"
        base["review"] = dict(
            projection=dict(
                session=session,
                head=client.head,
                studio_head=studio_head,
                calls=client.sequence,
                approved=False,
            ),
            stage="blocked" if blocked else "pending",
            blockers=["complete_self_test_required"] if blocked else [],
            submitted=reference["submitted"],
            status="pass",
            evidence=digest(canonical(reference)),
        )
    need(canonical(record) == canonical(base), "session_outcome")
    return dict(
        sends=client.attempts,
        acknowledged=client.sequence,
        committed=observed["committed"],
        probes=len(diagnostics),
        charged_stale_errors=int(not stop),
        losses=len(moments),
        outcome=base.get("review", {}).get("stage", base["terminal"]),
    )


def summarize(folder, data):
    need(exercise.lock(folder) == POLICY == data["policy"], "policy_binding")
    original = folder.parent / "v42"
    audit.load(original)
    lab = parse((original / "measurements.json").read_bytes())
    cases = data["cases"]
    need(
        data.keys() == {"image", "policy", "cases"}
        and data["image"] == lab["image"]
        and cases.keys() == exercise.CASES.keys(),
        "plan_binding",
    )
    need(len({r["session"] for r in cases.values()}) == len(cases), "reused_session")
    rows = {k: check(k, row, lab["cases"]["lowpass"]) for k, row in cases.items()}
    seals = [
        row["review"]["projection"]["studio_head"] for row in cases.values() if "review" in row
    ]
    need(len(seals) == len(set(seals)), "reused_projection")
    totals = {
        key: sum(row[key] for row in rows.values())
        for key in (
            "sends",
            "probes",
            "losses",
            "acknowledged",
            "committed",
            "charged_stale_errors",
        )
    }
    totals.update(
        sessions=len(rows),
        processes=len(rows) + totals["losses"],
        requests=totals["sends"] + totals["probes"],
        outcomes=dict(Counter(row["outcome"] for row in rows.values())),
        native_pass=len(seals),
        unique_designs=1,
        approved=0,
        model_calls=0,
    )
    return dict(totals=totals, cases=rows)


def load(folder):
    raw = {
        k: (folder / k).read_bytes() for k in ("protocol.json", "measurements.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == lock,
        "archive_lock",
    )
    report = summarize(folder, parse(raw["measurements.json"]))
    need(canonical(report) == raw["summary.json"], "summary_drift")
    return report
