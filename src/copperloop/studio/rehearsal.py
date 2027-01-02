"""Public scripted MCP exercise. No hidden tasks, models or live user projects."""

import asyncio
import sys
import time
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..extension import audit, controls, sandbox, trial
from ..revision import core
from . import host, ledger, probe, tools
from .tools import need

# New topology from an empty extension and value changes from a failing first draft.
EXPECTED = {
    "repair": ("lowpass", "adopted"),
    "create": ("divider", "adopted"),
    "decline": ("lowpass", "rejected"),
    "timeout": ("lowpass", "expired"),
    "partial": ("lowpass", "blocked"),
    "broken": ("open_circuit", "blocked"),
    "wrong": ("ripple", "blocked"),
    "drift": ("lowpass", "stale_draft"),
}


def protocol(folder):
    return dict(
        schema="studio-1",
        parent=audit.pinned(folder.parent / "v42"),
        results=audit.RESULTS,
        code=ledger.code()
        | {
            name: digest(Path(__file__).with_name(name + ".py").read_bytes())
            for name in ("host", "runner", "rehearsal")
        },
        plan=digest((folder / "PLAN.md").read_bytes()),
        expected={k: list(v) for k, v in EXPECTED.items()},
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need((folder / "protocol.json").read_bytes() == raw, "changed_rehearsal")
    return digest(raw)


def phases(case):
    first = None if case == "create" else controls.drawings()["nominal"]
    design = controls.drawings()[EXPECTED[case][0]]
    start = [
        ("brief", {}),
        ("anchors", {}),
        ("window", dict(x=124, y=130, radius=8, offset=0, limit=32)),
        ("draft", {}),
    ]
    if first:
        start.append(("self_test", dict(revision=0, plan=probe.standard())))
    action = ("propose", dict(design=design, revision=0))
    if case not in ("create", "broken"):
        action = (
            "edit",
            dict(
                values={p["ref"]: p["value"] for p in design["parts"] if p["ref"] != "TP101"},
                revision=0,
            ),
        )
    plan = probe.standard()
    if case == "partial":
        plan["conditions"] = [[100, 1, "nominal"]]
    finish = [
        ("draft", {}),
        action,
        ("edit", dict(revision=0, values={"R101": "22k"})),
        ("self_test", dict(revision=1, plan=plan)),
        ("submit", dict(revision=1)),
    ]
    return first, (start, finish)


async def exchange(root, head, steps):
    # Invoke the same installed interpreter. No host review tool is bound.
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "from copperloop.cli import main; raise SystemExit(main())",
            "studio",
            "serve",
            str(root),
            "--head",
            head,
        ],
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client,
    ):
        await client.initialize()
        actual = [entry.name for entry in (await client.list_tools()).tools]
        need(
            len(actual) == len(tools.ACTIONS) and set(actual) == set(tools.ACTIONS), "tool_exposure"
        )
        for tool, args in steps:
            reply = await client.call_tool(tool, args)
            need(not reply.isError, "protocol_rejection")
            result = reply.structuredContent
            stale = tool == "edit" and args["values"].get("R101") == "22k"
            need(
                result["ok"] is (not stale) and (not stale or result["error"] == "stale_revision"),
                "tool_rejection",
            )
            head = result["head"]
    ledger.open_session(root, head)
    return head


def exercise(ar, cache, image, out, key):
    start, phases_to_run = phases(key)
    out.mkdir()
    initial = None
    if start:
        initial = out / "initial.json"
        core._write_record(initial, start)
    session = out / "session"
    head = host.start(ar, cache, initial, session)["head"]
    heads = [head]
    for steps in phases_to_run:
        head = asyncio.run(exchange(session, head, steps))
        heads.append(head)
    dialog, _, _, events = ledger.open_session(session, head)
    base = trial.original(ar, cache)
    # Freeze the participant's handoff before running any separate approval or grader.
    host.deliver_for_test(base, dialog, out / "submitted")
    args = (ar, cache, initial, session, head, image)
    prepared = host.examine(*args)
    need(prepared.candidate == review.files(out / "submitted"), "proposal_drift")
    run = out / "review"
    result = host.stage(prepared, run, ttl=1 if key == "timeout" else 900)
    approval = result["approval_sha256"]
    item = dict(
        heads=heads,
        events=events,
        review=core._read_record(run / "proposal.json"),
        approval=approval,
        decision=None,
        reversion=None,
        terminal=None,
        grades={},
    )
    if key == "drift":
        initial.rename(out / "original.json")
        core._write_record(initial, controls.drawings()["ripple"])
        try:
            host.examine(*args)
        except ValueError as exc:
            need(
                str(exc) == "stale_draft" and not (run / "decision.claim").exists(),
                "unexpected_block",
            )
            item["terminal"] = "stale_draft"
        else:
            raise ValueError("stale_not_detected")
    else:
        if key == "timeout":
            time.sleep(1.05)
        updated = host.examine(*args)
        decision = host.decide(updated, run, out / "delivered", approval, key != "decline")
        item["decision"] = decision
        item["terminal"] = decision["status"]
        if item["terminal"] == "adopted":
            item["reversion"] = host.revert(run, out / "restored", approval)
            need(review.files(out / "restored") == prepared.original, "reversion_drift")
    for name in ("submitted", "delivered", "restored"):
        if (out / name).exists():
            record = trial.evaluate(image, base, review.files(out / name))
            core._write_record(out / (name + ".json"), record)
            item["grades"][name] = dict(
                sha256=digest(canonical(record)),
                submitted=record["submitted"],
                status=record["status"],
            )
    core._write_record(out / "record.json", item)
    return item


def run(folder, cache, image, out):
    core._fresh(out, (folder, cache))
    policy = lock(folder)
    image = sandbox.resolve(image)
    out.mkdir(parents=True)
    cases = {}
    for key in EXPECTED:
        item = exercise(folder.parent / "v42", cache, image, out / key, key)
        print(
            key,
            item["terminal"],
            item["grades"]["submitted"]["status"],
            file=sys.stderr,
            flush=True,
        )
        cases[key] = item
    need(lock(folder) == policy, "changed_protocol")
    data = dict(policy=policy, image=image, cases=cases)
    core._write_record(out / "measurements.json", data)
    return data
