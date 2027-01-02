"""Reexecute the deterministic participant offline, including conflict-based skips."""

import gzip
from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..chord.study import pin
from ..engineering.review import fingerprint
from ..ensemble import orders
from ..lineage import gateway
from ..revision import core
from ..transferlab.contract import need
from . import interface as api
from . import participant, session, study

POLICY = "22ddc90b977b6282c2e3b92784b00005eef90aace4217da6cce082fd747f2267"
RESULTS = "8582a8a3dad84179d49c55b71ee904f8bd8e0f04be0f328f10f36b54734ce194"


def pinned(folder):
    saved = core._read_record(folder / "protocol.json")
    need(
        pin(saved) == POLICY and pin(study.policy(folder, saved["guest"])) == POLICY, "panel_policy"
    )
    return saved


def replay(key, arm, row):
    w = session.Workshop(orders.pairs(key), arm)
    calls = []

    def query(name, args):
        reply = w.ask(name, args)
        calls.append(dict(name=name, args=args, response=pin(reply), size=len(gateway.wire(reply))))
        return reply

    expected = participant.solve(query)
    trial = row["trial"]
    trace = trial["trace"]
    count = len(calls)
    env = dict(
        readable=[],
        project=False,
        package=False,
        empty=True,
        uid=65532,
        modules=sorted(study.modules()),
    )
    need(
        pin(trial["environment"]) == pin(env)
        and trace["phase"] == "done"
        and trace["closed"] is True
        and trace["exit"] == 0,
        "isolation",
    )
    need(
        count == trace["attempts"] == trace["returned"]
        and len(trial["packets"]) == count + 3
        and trial["packets"][1] == 0
        and trial["packets"].count(0) == 1
        and all(type(n) is int and 0 <= n <= gateway.CAP for n in trial["packets"])
        and trace["sent"]
        == [len(gateway.wire(dict(mode="mcp"))), *[n for n in trial["packets"] if n]]
        and trace["received"][0] == len(gateway.wire(dict(environment=env)))
        and trace["received"][-1] == len(gateway.wire(dict(submission=expected)))
        and len(trace["received"]) == count + 5
        and all(type(n) is int and 0 < n <= gateway.CAP for n in trace["received"] + trace["sent"]),
        "wire_trace",
    )
    need(
        set(trial) == {"environment", "submission", "queries", "trace", "packets"}
        and pin(calls) == pin(trial["queries"])
        and pin(w.ledger) == pin(row["feedback"])
        and pin(expected) == pin(trial["submission"]),
        "decision_replay",
    )
    need(
        w.probes <= api.PROBES
        and w.routes <= 1
        and all(
            r["result"].get("generated_decoder") is False for r in w.ledger if r["tool"] == "route"
        ),
        "ownership",
    )
    return w, expected


def result(key, arm, row, records):
    if "issue" in row["trial"]:
        return dict(status="runtime_error", issue=row["trial"]["issue"])
    w, decision = replay(key, arm, row)
    probes = [r for r in w.ledger if r["tool"] == "probe"]
    first = probes[0]["arguments"] if probes else None
    base = dict(
        probes=w.probes,
        first=first,
        skipped=decision["skipped"],
        routes=w.routes,
        first_pass=bool(probes and probes[0]["result"]["ok"]),
        budget_used=w.probes == api.PROBES,
        replies=[p["result"] for p in probes],
        queries=len(row["trial"]["queries"]),
    )
    if decision["action"] == "defer":
        need(not w.selected and not w.routes, "no_handoff")
        return dict(base, status="defer")
    files = w.submitted()
    folder = fingerprint(api.board(files))
    need(folder in records, "missing_record")
    evaluated = api.score(w.groups, files, records[folder])
    return dict(base, **evaluated)


def summarize(rows):
    counts = Counter(x["status"] for x in rows)
    eligible = [x for x in rows if x["status"] != "runtime_error"]
    return dict(
        orders=len(rows),
        statuses=dict(counts),
        probes=sum(v["probes"] for v in eligible),
        routed=sum(v["routes"] for v in eligible),
        first=sum(v["first_pass"] for v in eligible),
        recovered=sum(v["status"] == "pass" and not v["first_pass"] for v in eligible),
        passed=counts["pass"],
        exhausted=sum(v["budget_used"] and v["status"] == "defer" for v in eligible),
        local_skips=sum(v["skipped"] for v in eligible),
    )


def audit(data):
    names = {k + "-" + a for k in orders.GROUPS for a in session.ARMS}
    need(data["policy"] == POLICY and set(data["sessions"]) == names, "cohort")
    totals = {}
    decisions = {}
    used = set()
    for arm in session.ARMS:
        choices = {}
        for key in orders.GROUPS:
            row = result(key, arm, data["sessions"][key + "-" + arm], data["measurements"])
            choices[key] = row
            if "board" in row:
                used.add(row["board"])
        totals[arm] = dict(
            regular=summarize([v for k, v in choices.items() if k not in ("M7", "M8")]),
            impossible=summarize([choices[k] for k in ("M7", "M8")]),
        )
        decisions[arm] = choices
    need(used == set(data["measurements"]), "extra_measurement")
    paired = []
    for k in orders.GROUPS:
        x = decisions["boolean"][k]
        y = decisions["counterexample"][k]
        if "runtime_error" in (x["status"], y["status"]):
            continue
        need(x["first"] == y["first"], "different_seed")
        if k not in ("M7", "M8"):
            paired.append(int(y["status"] == "pass") - int(x["status"] == "pass"))
    return dict(
        totals=dict(
            arms=totals,
            sessions=len(names),
            unique_panels=len(used),
            products=1,
            models=0,
            paired=dict(n=len(paired), gained=paired.count(1), lost=paired.count(-1)),
        ),
        decisions=decisions,
    )


def load(folder):
    pinned(folder)
    receipt = core._read_record(folder / "results.lock")
    need(pin(receipt) == RESULTS, "panel_lock")
    path = folder / "trials.json.gz"
    need(path.stat().st_size <= 2_000_000 and not path.is_symlink(), "archive")
    raw = path.read_bytes()
    need(digest(raw) == receipt["file"], "payload")
    data = parse(gzip.decompress(raw))
    need(pin(data) == receipt["first"] == receipt["repeat"], "batch_equality")
    summary = audit(data)
    need(
        pin(summary) == receipt["summary"]
        and canonical(summary) == (folder / "summary.json").read_bytes(),
        "totals",
    )
    return summary, data
