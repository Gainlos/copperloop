"""Isolated stdio clients and order-independent audit of their MCP traffic."""

import time
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..stresstest import participant as client
from ..transferlab.contract import need
from . import instrument


def bundle(arm):
    need(arm in client.ARMS, "policy")
    raw = (
        Path(client.__file__).read_bytes()
        + f'\n\ndef solve(ask):\n    return act(ask,"{arm}")\n'.encode()
    )
    return gateway.bundle(raw)


def identity():
    return dict(
        protocol=instrument.SCHEMAS,
        arms=list(client.ARMS),
        timeout=120,
        layer=runtime.LAYER,
        code={
            m.__name__: digest(Path(m.__file__).read_bytes())
            for m in (client, gateway, runtime, instrument)
        },
        clients={a: {k: digest(v) for k, v in bundle(a).items()} for a in client.ARMS},
    )


async def session(image, case, arm):
    start = time.monotonic_ns()
    service = instrument.Service(case)
    public = gateway.Public(instrument.SCHEMAS, service.ask)
    trail = await gateway.execute(image, bundle(arm), public=public, timeout=120)
    return dict(
        transport=trail, ledger=service.ledger, elapsed_ms=(time.monotonic_ns() - start) // 1000000
    )


def replay(row, case, arm):
    channel = row["transport"]
    trace = channel["trace"]
    calls = row["ledger"]
    need(type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= 0 and len(calls) <= 18, "budget")
    service = instrument.Service(case)
    decision = client.act(service.ask, arm)
    need(pin(calls) == pin(service.ledger[: len(calls)]), "transcript")
    if "issue" in channel:
        need(channel.keys() == {"issue", "trace"} and isinstance(channel["issue"], str), "issue")
        return dict(
            status="timeout" if channel["issue"] == "timeout" else "error",
            calls=len(calls),
            issue=channel["issue"],
        )
    need(len(calls) == 18 and pin(decision) == pin(channel["submission"]), "conclusion")
    env = dict(
        empty=True,
        modules=sorted(bundle(arm)),
        package=False,
        project=False,
        readable=[],
        uid=65532,
    )
    need(
        pin(env) == pin(channel["environment"])
        and trace["phase"] == "done"
        and trace["closed"] is True
        and trace["exit"] == 0,
        "environment",
    )
    packets = channel["packets"]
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
    need(pin(queries) == pin(channel["queries"]), "transport")
    return dict(status="complete", calls=len(calls), decision=decision)
