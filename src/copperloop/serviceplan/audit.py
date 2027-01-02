"""Audit two execution orders, recomputing decisions and validating file receipts."""

import gzip
from collections import Counter
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..revision import core
from ..servicebench import policy, runner
from ..transferlab.contract import need
from . import judge, participant, study, workshop

POLICY = "1e965ced67321d37a95b8d52562d3897a4c72e607605ab880cbf573fb2481595"
LOCK = "45f38dedfb7513be63f68cbc266149468b59c7d2f6c75279606b4a657efac652"


def protocol(folder):
    spec = core._read_record(folder / "protocol.json")
    need(pin(spec) == POLICY and digest((folder / "PLAN.md").read_bytes()) == spec["plan"], "plan")
    need(
        spec["prior"] == runner.LOCK
        and spec["layer"] == runtime.LAYER
        and spec["calls"] == gateway.LIMIT,
        "upstream",
    )
    need(spec["arms"] == list(study.ARMS) and pin(spec["tools"]) == pin(workshop.SCHEMAS), "scope")
    for k, expected in spec["code"].items():
        need(digest((Path(__file__).parent / (k + ".py")).read_bytes()) == expected, "drivers")
    for arm in study.ARMS:
        need(
            spec["modules"][arm] == {k: digest(v) for k, v in study.bundle(arm).items()},
            "participant",
        )
    return spec


def transport(channel, ledger, decision, arm):
    expected = dict(
        empty=True,
        modules=sorted(study.bundle(arm)),
        package=False,
        project=False,
        readable=[],
        uid=65532,
    )
    need(pin(expected) == pin(channel["environment"]), "isolation")
    trace = channel["trace"]
    count = len(ledger)
    need(trace["phase"] == "done" and trace["exit"] == 0 and trace["closed"] is True, "process")
    need(2 <= count == trace["attempts"] == trace["returned"] <= gateway.LIMIT, "calls")
    queries = [
        dict(
            name=t["name"],
            args=t["args"],
            response=pin(t["reply"]),
            size=len(gateway.wire(t["reply"])),
        )
        for t in ledger
    ]
    need(
        pin(queries) == pin(channel["queries"]) and pin(channel["submission"]) == pin(decision),
        "queries",
    )
    packets = channel["packets"]
    need(len(packets) == count + 3 and packets.count(0) == 1 and packets[1] == 0, "packets")
    need(
        trace["sent"] == [len(gateway.wire(dict(mode="mcp"))), *[n for n in packets if n]]
        and len(trace["received"]) == count + 5
        and trace["received"][0] == len(gateway.wire(dict(environment=expected)))
        and trace["received"][-1] == len(gateway.wire(dict(submission=decision)))
        and all(type(k) is int and 0 < k <= gateway.CAP for k in trace["sent"] + trace["received"]),
        "bytes",
    )


def replay(session, arm, task, native, baseline):
    channel = session["transport"]
    ledger = session["ledger"]
    need(type(session["elapsed_ms"]) is int and session["elapsed_ms"] >= 0, "clock")
    count = sum(t["name"] == "preview" for t in ledger)
    need(count <= workshop.LIMIT and len(ledger) <= gateway.LIMIT, "budget")
    metrics = dict(calls=len(ledger), previews=count, elapsed_ms=session["elapsed_ms"])
    if "issue" in session:
        issue = session["issue"]
        need(
            issue == channel["issue"] and "handoff" not in session and "submission" not in channel,
            "issue",
        )
        return dict(
            **metrics, ok=False, reason="timeout" if issue == "timeout" else "runtime", issue=issue
        )
    shop = workshop.Workshop(task["settings"])
    decision = participant.act(shop.ask, arm)
    need(pin(ledger) == pin(shop.ledger) and pin(decision) == pin(session["decision"]), "replay")
    transport(channel, ledger, decision, arm)
    result = judge.inspect(task, decision, ledger)
    if "parts" in decision:
        entry = native[pin(session["handoff"])]
        need(
            pin(entry["native"]) == pin(baseline["submitted"])
            and pin(entry["decision"]) == pin(decision)
            and pin(entry["index"]) == pin(session["handoff"]),
            "handoff",
        )
        if not decision["parts"]:
            need(entry["index"] == baseline["summary"]["files"], "original")
    else:
        need("handoff" not in session, "unexpected files")
        result["review_required"] = task["budget"] is None
        result["contains_proof"] = any(set(c) <= set(decision["review"]) for c in task["conflicts"])
    return dict(**metrics, **result)


def batch(archive, trial, native, reverse):
    tasks, baseline = runner.load(archive.parent / "v85")
    need(trial["protocol"] == POLICY and trial["reverse"] is reverse, "binding")
    expected = {k + "-" + a for k in policy.SELECTED for a in study.ARMS}
    need(set(trial["sessions"]) == expected, "population")
    result = {}
    for key, row in trial["sessions"].items():
        name, arm = key.split("-")
        result[key] = replay(row, arm, tasks["tasks"][name], native, baseline)
    return result


def summarize(results):
    table = {}
    for arm in study.ARMS:
        rows = [results[k + "-" + arm] for k in policy.SELECTED]
        reasons = Counter(r["reason"] for r in rows)
        table[arm] = dict(
            cases=len(rows),
            passed=sum(r["ok"] for r in rows),
            delivered=sum("parts" in r for r in rows),
            limits_met=sum(r.get("failures") == [] for r in rows),
            justified_review=sum(r.get("review_required", False) for r in rows),
            minimal_review=reasons["bounded_review"],
            calls=sum(r["calls"] for r in rows),
            previews=sum(r["previews"] for r in rows),
            all_previews_used=sum(r["previews"] == workshop.LIMIT for r in rows),
            runtime=reasons["runtime"],
            timeout=reasons["timeout"],
            failed_tasks=sum(
                not r["ok"] and r["reason"] not in ("runtime", "timeout") for r in rows
            ),
            reasons=dict(reasons),
        )
    return table


def validate(archive, record):
    protocol(archive)
    native = record["native"]
    batches = record["batches"]
    need(len(batches) == 2, "batches")
    used = {pin(s["handoff"]) for x in batches for s in x["sessions"].values() if "handoff" in s}
    need(set(native) == used, "receipts")
    graded = [batch(archive, x, native, i == 1) for i, x in enumerate(batches)]
    compared = [
        {
            k: pin({field: v for field, v in s.items() if field != "elapsed_ms"})
            for k, s in x["sessions"].items()
        }
        for x in batches
    ]
    differences = [k for k in sorted(compared[0]) if compared[0][k] != compared[1][k]]
    return dict(
        arms=summarize(graded[0]),
        reverse=summarize(graded[1]),
        different=differences,
        versions=len(native),
    ), graded


def load(folder):
    meta = core._read_record(folder / "study.json")
    raw = folder / "trials.json.gz"
    need(pin(meta) == LOCK and not raw.is_symlink() and raw.stat().st_size < 2_000_000, "study")
    content = raw.read_bytes()
    need(digest(content) == meta["digest"], "payload")
    record = parse(gzip.decompress(content))
    summary, graded = validate(folder, record)
    need(pin(summary) == pin(meta["summary"]) and pin(graded) == meta["scores"], "scores")
    return summary, graded, record
