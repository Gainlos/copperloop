"""Reusable guest and ledger protocol, independent of the host measurement adapter."""

import asyncio
import time
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab.contract import need
from . import instrument, participant


def bundle(arm):
    need(arm in instrument.ARMS, "policy")
    source = (
        Path(participant.__file__).read_bytes()
        + f'\n\ndef solve(ask):\n    return act(ask,"{arm}")\n'.encode()
    )
    return gateway.bundle(source)


def identity():
    return dict(
        code={
            k: digest((Path(__file__).parent / (k + ".py")).read_bytes())
            for k in (
                "transfer",
                "participant",
                "instrument",
                "../lineage/runtime",
                "../lineage/gateway",
            )
        },
        modules={arm: {n: digest(v) for n, v in bundle(arm).items()} for arm in instrument.ARMS},
        arms=list(instrument.ARMS),
        timeout=120,
        tools=instrument.SCHEMAS,
        limit=instrument.LIMIT,
        layer=runtime.LAYER,
        calls=gateway.LIMIT,
    )


async def session(image, arm, meter):
    start = time.perf_counter_ns()
    public = gateway.Public(instrument.SCHEMAS, meter.ask)
    trial = await gateway.execute(image, bundle(arm), public=public, timeout=120)
    result = dict(
        transport=trial,
        ledger=meter.ledger,
        decision=meter.decision,
        elapsed_ms=(time.perf_counter_ns() - start) // 1000000,
    )
    if "issue" in trial:
        result["issue"] = trial["issue"]
    else:
        need(
            meter.decision is not None and pin(meter.decision) == pin(trial["submission"]),
            "decision",
        )
    return result


async def execute(spec, out, bindings, *, reverse=False):
    need(
        pin(spec["client"]) == pin(identity()) and runtime.inspect(spec["image"]) == spec["image"],
        "runtime",
    )
    need(".." not in out.parts, "path")
    core._fresh(out, (Path(__file__).parent,))
    out.mkdir(parents=True)
    keys = [(n, arm) for n in spec["orders"] for arm in instrument.ARMS]
    results = {}
    for name, arm in keys[::-1] if reverse else keys:
        tag = name + "-" + arm
        need(tag not in results and Path(tag).name == tag, "key")
        meter = bindings(name)
        record = await session(spec["image"], arm, meter)
        core._write_record(out / (tag + ".json"), record)
        results[tag] = record
        print(tag, len(record["ledger"]), record.get("issue", record["decision"]), flush=True)
    data = dict(policy=pin(spec), reverse=reverse, sessions=results)
    core._write_record(out / "trial.json", data)
    return data


def run(*args, **opts):
    return asyncio.run(execute(*args, **opts))


def replay(session, arm, meter):
    channel = session["transport"]
    calls = session["ledger"]
    probes = sum(t["name"] == "probe" for t in calls)
    need(
        type(session["elapsed_ms"]) is int
        and session["elapsed_ms"] >= 0
        and probes <= instrument.LIMIT
        and len(calls) <= gateway.LIMIT,
        "budget",
    )
    stats = dict(probes=probes, cap=probes == instrument.LIMIT)
    if "issue" in session:
        issue = session["issue"]
        need(set(channel) == {"issue", "trace"} and issue == channel["issue"], "issue")
        return dict(**stats, status="timeout" if issue == "timeout" else "runtime", issue=issue)
    decision = participant.act(meter.ask, arm)
    need(pin(calls) == pin(meter.ledger) and pin(session["decision"]) == pin(decision), "replay")
    env = dict(
        empty=True,
        modules=sorted(bundle(arm)),
        package=False,
        project=False,
        readable=[],
        uid=65532,
    )
    packets = channel["packets"]
    trace = channel["trace"]
    need(
        pin(env) == pin(channel["environment"])
        and trace["phase"] == "done"
        and trace["closed"] is True
        and trace["exit"] == 0,
        "guest",
    )
    need(
        len(packets) == len(calls) + 3
        and packets[1] == 0
        and packets.count(0) == 1
        and len(calls) == trace["attempts"] == trace["returned"],
        "packet count",
    )
    need(
        trace["sent"] == [len(gateway.wire(dict(mode="mcp"))), *[n for n in packets if n]]
        and len(trace["received"]) == len(calls) + 5
        and trace["received"][0] == len(gateway.wire(dict(environment=env)))
        and trace["received"][-1] == len(gateway.wire(dict(submission=decision)))
        and all(type(n) is int and 0 < n <= gateway.CAP for n in trace["sent"] + trace["received"]),
        "wire",
    )
    queries = [
        dict(
            name=t["name"],
            args=t["args"],
            response=pin(t["reply"]),
            size=len(gateway.wire(t["reply"])),
        )
        for t in calls
    ]
    need(
        pin(queries) == pin(channel["queries"]) and pin(decision) == pin(channel["submission"]),
        "transport",
    )
    first = next((i for i, v in enumerate(meter.observations.values()) if min(v) >= 0), None)
    if "levels" in decision:
        edits = sum(x != y for x, y in zip(decision["levels"], meter.origin, strict=True))
        return dict(**stats, status="selected", first=first, edits=edits)
    return dict(**stats, status="deferred", first=first)


def paired(spec, batches, bindings):
    need(len(batches) == 2 and pin(spec["client"]) == pin(identity()), "protocol")
    grades = []
    fingerprints = []
    for i, b in enumerate(batches):
        need(b["policy"] == pin(spec) and b["reverse"] is bool(i), "binding")
        keys = {name + "-" + a for name in spec["orders"] for a in instrument.ARMS}
        need(keys == set(b["sessions"]), "population")
        grades.append({})
        fingerprints.append({})
        for name in spec["orders"]:
            for arm in instrument.ARMS:
                tag = name + "-" + arm
                session = b["sessions"][tag]
                grades[i][tag] = replay(session, arm, bindings(name))
                fingerprints[i][tag] = pin({k: v for k, v in session.items() if k != "elapsed_ms"})
    different = sorted(k for k in keys if fingerprints[0][k] != fingerprints[1][k])
    return grades, different
