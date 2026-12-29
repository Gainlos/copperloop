"""E10 search ablation. Only explicit submissions can call the PCB router and grader."""

import asyncio
import json
import re
from concurrent.futures import ProcessPoolExecutor
from typing import get_args

from ...benchmark.runner import workspace
from ...models import live_model
from ...trial import kicad_version
from ..report import render
from ..runner import write
from . import team
from .orders import LIMIT, PAIRS
from .planner import PROMPT, execute, feedback, won
from .report import audit_view, require, summarize, validate_row
from .runner import export, replay_case
from .search import Goal, shortlist

PROTOCOL = "eco-search-0.7.6"
ARMS = ("cold", "static", "adaptive")
GOALS = get_args(Goal)
ORDER = PAIRS["E10"]


def schedule(n):
    for repeat, goal in enumerate(GOALS, 1):
        yield "solver", repeat, goal
    for r in range(n):
        k = r % len(ARMS)
        for arm in ARMS[k:] + ARMS[:k]:
            yield arm, r + 1, None


def design(n):
    return dict(
        case=ORDER.id,
        repeats=n,
        limits=dict(
            submissions=LIMIT, probes=1, pairs=6, requests=7, tools=6, tokens=32000, seconds=150
        ),
        instructions={a: team.instructions(PROMPT, a) for a in ARMS},
        schedule=[list(s) for s in schedule(n)],
    )


def session(root, arm, repeat, goal, model, dsh, first=None, *, controller=None):
    folder = root / arm / f"r{repeat:02}"
    folder.mkdir(parents=True)
    view = json.loads((root / "observation.json").read_bytes())
    solver = controller is not None or arm in ("solver", "handoff")
    if controller is not None:
        active = controller(goal, arm)
    else:
        active = team.control(goal, first) if solver else live_model(model, dsh=dsh)
    result = asyncio.run(
        execute(
            folder, root / "before.kicad_pcb", view, active, policy="adaptive" if solver else arm
        )
    )
    if solver:
        # FunctionModel provides estimated counters, with no provider token usage.
        result["usage"].update(input_tokens=0, output_tokens=0)
    trace = json.loads((folder / "trace.json").read_bytes())
    events = [[e["tool"], e["outcome"]] for e in trace if e.get("outcome")]
    row = dict(arm=arm, repeat=repeat, events=events, **result)
    write(folder / "result.json", row)
    print(
        arm, repeat, len(row["attempts"]), any(map(won, row["attempts"])), row["error"], flush=True
    )
    return row


def run(root, args):
    if args.live:
        if not re.fullmatch(r"deepseek:[\w.\-]+", args.model):
            raise ValueError("Expected deepseek:MODEL")
        live_model(args.model, dsh=args.dsh)
    n = args.repeats if args.live else 0
    _, view = export(root, ORDER, args.cache)
    data = dict(
        protocol=PROTOCOL,
        model=args.model if args.live else None,
        kicad=kicad_version(),
        design=design(n),
        view=view,
    )
    write(root / "design.json", data)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [pool.submit(session, root, *slot, data["model"], args.dsh) for slot in schedule(n)]
        data["rows"] = [job.result() for job in jobs]
    write(root / "summary.json", data)
    return data


def seeds(data):
    """The only information passed across the handoff boundary."""
    for r in data["rows"]:
        if r["arm"] == "adaptive" and r["attempts"]:
            yield r["repeat"], r["probes"][0]["search"]["goal"], r["attempts"][0]["proposal"]


def handoff(root, data, cache):
    if "handoff" in data or not data["design"]["repeats"]:
        raise ValueError("Expected an original live E10 search archive")
    audit(data)
    _, view = export(root, ORDER, cache)
    require(
        view == data["view"] and kicad_version() == data["kicad"],
        "changed starting project or KiCad",
    )
    inputs = list(seeds(data))
    if not inputs:
        raise ValueError("No adaptive first submissions to hand off")
    # Reproduce the probe and first submission from scratch. The worker receives no later actions.
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = [
            pool.submit(session, root, "handoff", i, goal, None, False, first)
            for i, goal, first in inputs
        ]
        rows = [j.result() for j in jobs]
    return dict(data, handoff=rows)


def validate_session(row, view, slot, batches, first=None, *, scripted=False):
    arm, repeat, goal = slot
    controlled = scripted or arm in ("solver", "handoff")
    require((row["arm"], row["repeat"]) == (arm, repeat), "session order")
    attempts = row["attempts"]
    probes = row["probes"]
    plain = [feedback(t, LIMIT - i) for i, t in enumerate(attempts, 1)]
    validate_row(dict(row, replies=plain), view, PAIRS[view["order"]["id"]])
    require(len(row["replies"]) == len(attempts), "reply count")
    tools = [name for name, status in row["events"] if status == "success"]
    expected = (
        ["inspect_pair"]
        + (["probe_sites" if arm == "cold" else "search_pair"] if probes else [])
        + ["submit_pair"] * len(attempts)
    )
    require(
        tools == expected or (not tools and not probes and not attempts and row["error"]),
        "tool sequence",
    )
    require(
        all(
            isinstance(name, str) and status in ("success", "retry")
            for name, status in row["events"]
        ),
        "events",
    )
    if probes:
        require(
            all(isinstance(issue, dict) for issue in probes[0]["reply"]["placement_problems"]),
            "probe response",
        )
    require(len(tools) == row["usage"]["tool_calls"], "call count")
    if arm == "cold":
        require(
            all(set(p) == {"sites", "reply"} for p in probes) and plain == row["replies"],
            "baseline",
        )
        return
    if not probes:
        require(row["error"] and not attempts and not controlled, "missing search")
        return
    batch = probes[0]
    search = batch["search"]
    mode = search["goal"]
    require(mode in GOALS and (goal is None or mode == goal), "search preference")
    if mode not in batches:
        batches[mode] = shortlist(view, mode)
    require(search == batches[mode], "shortlist")
    require(batch["sites"] == [dict(a=c["a"], b=c["b"]) for c in search["choices"]], "probe inputs")
    require(
        set(batch) == {"reply", "search", "sites"}
        and set(batch["reply"]) == {"placement_problems"},
        "probe fields",
    )
    pick = first or team.pick_first(dict(search=search, **batch["reply"]))
    if controlled:
        # Deterministic policies may stop without a proposal only if their search ran out.
        expected_error = "NoSubmission" if arm != "handoff" and pick is None else None
        require(
            row["error"] == expected_error
            and row["usage"]["input_tokens"] == row["usage"]["output_tokens"] == 0,
            "control",
        )
    for i, t in enumerate(attempts):
        if controlled:
            require(t["proposal"] == pick, "control action")
        reply = plain[i]
        if arm != "static" and reply["remaining"]:
            reply["advice"] = team.advise(view, batch, attempts[: i + 1], plain[: i + 1])
            pick = (reply["advice"] or {}).get("proposal")
        else:
            pick = None
        require(row["replies"][i] == reply, "feedback or solver update")
    if controlled:
        require(pick is None, "unfinished control")


def metrics(rows):
    advice = followed = first_choice = first_known = 0
    for r in rows:
        if not r["probes"] or not r["attempts"]:
            continue
        b = r["probes"][0]
        first = r["attempts"][0]["proposal"]
        if r["arm"] != "cold":
            first_choice += first == team.pick_first(dict(search=b["search"], **b["reply"]))
        first_known += dict(a=first["a"], b=first["b"]) in b["sites"]
        for reply, t in zip(r["replies"][:-1], r["attempts"][1:], strict=True):
            if reply.get("advice"):
                advice += 1
                followed += reply["advice"]["proposal"] == t["proposal"]
    return dict(
        **summarize(rows),
        first_probed=first_known,
        first_recommended=first_choice,
        advice_with_next_attempt=advice,
        followed=followed,
        retries=sum(status == "retry" for r in rows for _, status in r["events"]),
        site_checks=sum(len(p["sites"]) for r in rows for p in r["probes"]),
    )


def audit(data):
    try:
        n = data["design"]["repeats"]
        require(
            type(n) is int
            and n in (0, *range(2, 9))
            and data["protocol"] == PROTOCOL
            and data["design"] == design(n),
            "design",
        )
        require(
            (n and re.fullmatch(r"deepseek:[\w.\-]+", data["model"]))
            or (not n and data["model"] is None),
            "model",
        )
        audit_view(data["view"], ORDER)
        batches = {}
        for row, slot in zip(data["rows"], schedule(n), strict=True):
            validate_session(row, data["view"], slot, batches)
        stats = {
            arm: metrics([r for r in data["rows"] if r["arm"] == arm]) for arm in (*ARMS, "solver")
        }
        if "handoff" in data:
            require(n and data["handoff"], "empty handoff")
            parents = {r["repeat"]: r for r in data["rows"] if r["arm"] == "adaptive"}
            for (i, goal, first), row in zip(seeds(data), data["handoff"], strict=True):
                validate_session(row, data["view"], ("handoff", i, goal), batches, first)
                source = parents[i]
                require(
                    row["probes"] == source["probes"]
                    and row["attempts"][0] == source["attempts"][0],
                    "changed first attempt",
                )
            stats["handoff"] = metrics(data["handoff"])
        return stats
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed search evidence") from exc


def main(args, prior):
    root = workspace(args.out)
    data = prior or run(root, args)
    if args.action == "handoff":
        data = handoff(root, data, args.cache)
    stats = audit(data)
    if args.action == "replay":
        replay_case(
            root,
            ORDER.id,
            data["view"],
            dict(sweep=[], copy=None),
            data["rows"] + data.get("handoff", []),
            args.cache,
        )
    if args.action in ("replay", "handoff"):
        write(root / "summary.json", data)
    render(root, dict(data, stats=stats), stats, "search.html")
    return int(not prior and any(r["error"] for r in data["rows"]))
