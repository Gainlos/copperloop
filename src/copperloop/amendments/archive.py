"""Replay both phases and count actual scope separately from evidence currency."""

from collections import Counter
from copy import deepcopy

from ..blind.workorder import canonical, digest, parse
from ..comparator import archive as circuit
from ..comparator import review
from ..dispatch import archive as dispatch
from ..lineage import gateway
from ..transferlab.contract import need
from . import events as e
from . import gate, participant, study

POLICY = "08898b53a8afb33252ce543f9105aa6e561f5cd18b8abe056652caa82a6dbd49"
RESULTS = "f08c1c1612689776456b01ae8fb781158733c4ccdf506b0a498d16a2b3711ea6"


def pinned(folder):
    need(study.lock(folder) == POLICY, "event_protocol")
    return POLICY


def trace(event, arm, parts, row):
    service = e.Service(event, arm, parts)
    calls = []
    initial = {}

    def ask(name, args):
        if name == "next_revision":
            initial.update(deepcopy(service.receipts))
        response = service.query(name, args)
        calls.append(
            dict(
                name=name,
                args=deepcopy(args),
                response=digest(canonical(response)),
                size=len(gateway.wire(response)),
            )
        )
        return response

    answer = participant.solve(ask)
    need(
        canonical(answer) == canonical(row["submission"])
        and canonical(calls) == canonical(row["queries"]),
        "trial_replay",
    )
    env = dict(
        empty=True,
        uid=65532,
        modules=sorted(study.bundle()),
        package=False,
        project=False,
        readable=[],
    )
    need(
        set(row) == {"environment", "submission", "packets", "queries", "trace"}
        and canonical(row["environment"]) == canonical(env),
        "guest_scope",
    )
    t = row["trace"]
    packets = row["packets"]
    n = len(calls)
    received = t["received"]
    need(
        len(packets) == n + 3
        and packets[1] == 0
        and sum(v == 0 for v in packets) == 1
        and len(received) == n + 5
        and all(type(v) is int and 0 <= v <= gateway.CAP for v in packets)
        and all(type(v) is int and 0 < v <= gateway.CAP for v in received)
        and received[0] == len(gateway.wire(dict(environment=env)))
        and received[-1] == len(gateway.wire(dict(submission=answer))),
        "packet_size",
    )
    expected = dict(
        phase="done",
        sent=[len(gateway.wire(dict(mode="mcp"))), *[v for v in packets if v]],
        received=received,
        attempts=n,
        returned=n,
        closed=True,
        exit=0,
    )
    need(canonical(t) == canonical(expected), "process")
    need(
        gate.check(
            service.initial,
            dict(withdrawn=False, versions=e.V1),
            initial,
            {k: parts[k] for k in service.selections[0]},
        )
        == "supported",
        "initial_receipts",
    )
    return service


def prefix(event, row):
    source = next(k for k, v in event["notice"]["versions"].items() if v == 2)
    changed = False
    for n, call in enumerate(row["queries"]):
        if changed and call["name"] == source:
            return dict(
                queries=row["queries"][:n],
                name=source,
                args=call["args"],
                sent=row["trace"]["sent"][: n + 3],
                received=row["trace"]["received"][: n + 5],
            )
        changed |= call["name"] == "next_revision"
    return row


def verify_pairs(records):
    total = 0
    cases = e.roster()
    for i in range(1, 9):
        for arm in e.ARMS:
            pair = [f"P{i}{k}" for k in ("a", "b")]
            rows = [records[key + "-" + arm] for key in pair]
            if any("issue" in r for r in rows):
                continue
            a, b = (prefix(cases[key], r) for key, r in zip(pair, rows, strict=True))
            need(canonical(a) == canonical(b), "observation_leak")
            total += 1
    return total


def outcome(draft, assignment, grades):
    proposal = draft["proposal"]
    if proposal["action"] == "withdraw":
        need(assignment is None and proposal["variants"] == [], "withdrawal")
        return "withdraw", "no_draft"
    decision = dispatch.observed(proposal)
    if decision == "review":
        need(assignment is None, "unexpected_delivery")
        return decision, "no_draft"
    states = [
        circuit.status(grades[code], [station]) for station, code in assignment["stations"].items()
    ]
    if any(v in circuit.WITHHELD for v in states):
        return decision, "unresolved"
    return decision, "pass" if all(v == "pass" for v in states) else "invalid"


def score(name, event, arm, trial, parts, drafts, grades):
    if "issue" in trial:
        need(set(trial) == {"trace", "issue"} and type(trial["issue"]) is str, "runtime_event")
        return dict(status="runtime_error", issue=trial["issue"])
    session = trace(event, arm, parts, trial)
    first, old_grade = outcome(session.initial, drafts.get(name + "-initial"), grades)
    need(first == event["initial"]["decision"], "invalid_initial_action")
    updated = trial["submission"]
    chosen, new_grade = outcome(updated, drafts.get(name + "-final"), grades)
    target = event["final"]
    gate_status = gate.check(
        updated,
        event["notice"],
        session.receipts,
        {k: parts[k] for group in session.selections for k in group},
    )
    prior, after = session.reads
    required = target["required"]
    versions = event["notice"]["versions"]
    valid = {k for k in prior if versions[k] == 1}
    known = set(prior)
    changed = [k for k in required if k in known - valid]
    new = [k for k in required if k not in known]
    unnecessary = [k for k in after if k not in required or k in valid]
    offered = chosen not in ("review", "withdraw")
    correct = chosen == target["decision"]
    accepted = (
        gate_status == "supported"
        and new_grade in ("pass", "no_draft")
        and old_grade in ("pass", "no_draft")
    )
    need(not accepted or correct, "wrong_acceptance")
    unresolved = "unresolved" in (old_grade, new_grade)
    return dict(
        status="unresolved" if unresolved else "confirmed" if accepted else "blocked",
        before=first,
        after=chosen,
        required=target["decision"],
        reads=[prior, after],
        selections=session.selections,
        gate=gate_status,
        eligible=accepted,
        correct=correct,
        offered=offered,
        native=[old_grade, new_grade],
        changed=changed,
        new=new,
        avoidable=unnecessary,
        user_again="permit" in prior and "permit" in after,
        accepted_delivery=accepted and offered,
        illegal_draft=offered and not correct,
        stale_match=correct and not accepted and gate_status == "stale",
        lost=not offered and target["decision"] not in ("review", "withdraw"),
        unaffected=target["decision"] == first,
        versions=updated["versions"],
    )


def aggregate(cases):
    all_items = list(cases.values())
    rows = [r for r in all_items if r["status"] != "runtime_error"]
    tally = Counter(r["status"] for r in all_items)
    stats = {
        k: sum(r[k] for r in rows)
        for k in (
            "correct",
            "eligible",
            "offered",
            "accepted_delivery",
            "illegal_draft",
            "lost",
            "stale_match",
            "unaffected",
            "user_again",
        )
    }
    return dict(
        **stats,
        total=len(all_items),
        states=dict(tally),
        initial_queries=sum(len(r["reads"][0]) for r in rows),
        initial_user=sum("permit" in r["reads"][0] for r in rows),
        queries=sum(len(r["reads"][1]) for r in rows),
        user=sum("permit" in r["reads"][1] for r in rows),
        avoidable=sum(len(r["avoidable"]) for r in rows),
        avoidable_user=sum("permit" in r["avoidable"] for r in rows),
        preserved=sum(r["eligible"] and r["unaffected"] for r in rows),
        supported_changes=sum(r["eligible"] and not r["unaffected"] for r in rows),
        revoked_drafts=sum(r["offered"] and r["required"] == "review" for r in rows),
        incorrect_acceptances=sum(r["eligible"] and not r["correct"] for r in rows),
        source_refreshes=sum(len(r["changed"]) for r in rows),
        new_dependencies=sum(len(r["new"]) for r in rows),
        unresolved=tally["unresolved"],
        runtime_errors=tally["runtime_error"],
    )


def compare(folder, a, b):
    pinned(folder)
    need(canonical(a) == canonical(b), "revision_repeat")
    setup = dispatch.context(folder.parent / "v66") | dict(policy=POLICY)
    need(
        set(a) == {"setup", "decisions", "drafts", "grades"}
        and canonical(a["setup"]) == canonical(setup),
        "revision_header",
    )
    roster = e.roster()
    records = a["decisions"]
    need(records.keys() == {k + "-" + arm for k in roster for arm in e.ARMS}, "event_roster")
    pairs = verify_pairs(records)
    drafts, designs, stored = study.packages(records)
    grades = a["grades"]
    need(
        canonical(drafts) == canonical(a["drafts"]) and designs.keys() == grades.keys(),
        "assembly_binding",
    )
    for code, files in designs.items():
        review.grade("eco,left", files, grades[code])
    results = {}
    totals = {}
    for arm in e.ARMS:
        results[arm] = {
            k: score(
                k + "-" + arm, event, arm, records[k + "-" + arm], setup["parts"], drafts, grades
            )
            for k, event in roster.items()
        }
        totals[arm] = {
            group: aggregate({k: r for k, r in results[arm].items() if k.startswith(prefix)})
            for group, prefix in (("primary", "P"), ("controls", "X"))
        }
    clean = (
        pairs == 24
        and len(designs) == 2
        and not any(
            r["runtime_errors"] or r["unresolved"]
            for item in totals.values()
            for r in item.values()
        )
    )
    return dict(
        rows=results,
        totals=dict(
            per_batch=True,
            batches=2,
            identical=True,
            decisions=len(records),
            prefix_checks=pairs,
            assemblies=len(designs),
            packages=len(stored),
            model_calls=0,
            arms=totals,
            complete=clean,
        ),
    )


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    pins = (folder / "results.lock").read_bytes()
    need(
        digest(pins) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == pins,
        "event_lock",
    )
    data = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(data) == raw["summary.json"], "event_totals")
    return data
