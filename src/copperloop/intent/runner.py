"""Calibrate paired work orders, run policies and replay only bounded decisions."""

import asyncio
import json
from dataclasses import asdict
from pathlib import Path
from statistics import mean

from ..benchmark.runner import workspace
from ..board import read_board
from ..models import DEFAULT_MODEL, live_model
from ..real.edit import prepare
from ..real.sources import DEFAULT_CACHE, SOURCES
from ..routing.board import stabilize_import
from ..trial import kicad_version
from .controller import MODES, execute
from .dataset import LIMIT, TASKS, USB, Plan
from .problem import inputs

DATASET = "intent-0.5.2"
DONE = ("routed", "escalated")


def arguments(cmd):
    parser = cmd.add_parser("intent", help="Evaluate natural-language PCB work orders")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "run", "verify", "replay"):
        item = sub.add_parser(action)
        if action == "replay":
            item.add_argument("summary", type=Path)
        else:
            item.add_argument("--case", choices=TASKS, action="append", default=[])
        if action != "list":
            item.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
            item.add_argument("--out", type=Path, default=Path("runs"))
        if action == "run":
            item.add_argument("--mode", choices=(*MODES, "all"), default="all")
            item.add_argument("--live", action="store_true", help="Include the language model")
            item.add_argument("--model", help=f"Default {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Local DeepSeek key, requires --live"
            )


def result(p, mode, attempts, error=None, usage=None):
    last = attempts[-1] if attempts else {}
    outcome = "error" if error else last["outcome"]
    return dict(
        case=p.task.id,
        mode=mode,
        conflict=p.conflict,
        outcome=outcome,
        resolved=outcome == ("escalated" if p.conflict else "routed"),
        score=last["score"] if not error else 0,
        attempts=attempts,
        error=error,
        usage=usage,
    )


def aggregate(rows):
    stats = {}
    for mode in MODES:
        items = [r for r in rows if r["mode"] == mode]
        if not items:
            continue
        physical = [r for r in items if not r["conflict"]]
        a = [a for r in items for a in r["attempts"]]
        stats[mode] = dict(
            tasks=len(items),
            solvable=len(physical),
            routed=sum(r["outcome"] == "routed" for r in physical),
            escalated=sum(r["outcome"] == "escalated" and r["conflict"] for r in items),
            resolved=sum(r["resolved"] for r in items),
            first_pass=sum(r["resolved"] and len(r["attempts"]) == 1 for r in items),
            errors=sum(bool(r["error"]) for r in items),
            attempts=len(a),
            writes=sum(t["written"] for t in a),
            denied=sum("denied" in t for t in a),
            mean_score=round(mean(r["score"] for r in physical), 3) if physical else None,
            **{
                key: round(sum(r["usage"][key] for r in items), 2)
                if all(r["usage"] and r["usage"][key] is not None for r in items)
                else None
                for key in (
                    "elapsed_seconds",
                    "requests",
                    "tool_calls",
                    "input_tokens",
                    "output_tokens",
                )
            },
        )
    return stats


def controls(p, folder):
    """Host-only witnesses, including a matched wrong decision for the same board."""
    clk = Plan(action="route", order=["SWCLK", "SWDIO", "SWO"], grid_mm=0.15)
    swo = Plan(action="route", order=["SWO", "SWCLK", "SWDIO"])
    separate = Plan(action="route", order=list(USB[::-1]))
    pair = Plan(action="pair")
    accept = Plan(action="accept")
    review = Plan(action="review", measured_mm=0.184314, limit_mm=0.05)
    good, bad = {
        "I1": (clk, swo),
        "I2": (swo, clk),
        "I3": (separate, accept),
        "I4": (pair, separate),
        "I5": (pair, Plan(action="route", order=list(p.task.group.signals))),
        "I6": (Plan(action="tune"), pair),
        "I7": (review, accept),
        "I8": (Plan(action="accept", measured_mm=0.184314, limit_mm=0.25), review),
    }[p.task.id]
    checks = {k: p.attempt(folder / k, plan) for k, plan in (("positive", good), ("negative", bad))}
    if (
        checks["positive"]["outcome"] != ("escalated" if p.conflict else "routed")
        or checks["negative"]["outcome"] in DONE
    ):
        raise ValueError(f"Uncalibrated work order {p.task.id}")
    return checks


def load_replay(path):
    try:
        data = json.loads(path.read_bytes())
        if data["dataset"] != DATASET or data["source"] != SOURCES["stm32"]["commit"]:
            raise ValueError("Expected pinned v0.5.2 evidence")
        rows = data["cases"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= len(MODES) * len(TASKS):
            raise ValueError("Unexpected number of work orders")
        prior = {}
        for r in rows:
            key, mode = r["case"], r["mode"]
            if key not in TASKS or mode not in MODES or mode in prior.get(key, {}):
                raise ValueError("Unknown or repeated work order")
            if r["error"] or not 1 <= len(r["attempts"]) <= LIMIT:
                raise ValueError("Expected completed work orders within budget")
            if data["inputs"][key]["brief"] != json.loads(json.dumps(asdict(TASKS[key]))):
                raise ValueError("Work order has changed")
            for a in r["attempts"]:
                Plan.model_validate(a["plan"])
            prior.setdefault(key, {})[mode] = r
        return prior, data["inputs"]
    except (TypeError, KeyError) as exc:
        raise ValueError("Malformed work order evidence") from exc


def replay(p, folder, prior):
    records = []
    for i, a in enumerate(prior["attempts"], 1):
        if records and records[-1]["outcome"] in DONE:
            raise ValueError("Extra decision after resolution")
        records.append(p.attempt(folder / f"{i:02}", Plan.model_validate(a["plan"])))
    row = result(p, prior["mode"], records)
    row["match"] = all(v == prior.get(k) for k, v in row.items() if k != "usage")
    return row


def persist(root, data):
    data["metrics"] = aggregate(data["cases"])
    dest = root / "summary.json"
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(dest)


async def run(args):
    prior, expected = load_replay(args.summary) if args.action == "replay" else ({}, {})
    tasks = [TASKS[k] for k in (prior or dict.fromkeys(args.case) or TASKS)]
    if args.action == "list":
        for t in tasks:
            print(f"{t.id} · {t.title} · {t.prompt}")
        return 0
    modes = MODES[:-1]
    model = None
    if args.action == "run":
        if not args.live and (args.dsh or args.model or args.mode == "agent"):
            raise ValueError("Add --live to authorize model access")
        if args.live:
            if args.mode not in ("all", "agent"):
                raise ValueError("Use --live with agent or all")
            model = live_model(args.model or DEFAULT_MODEL, dsh=args.dsh)
            modes = MODES
        if args.mode != "all":
            modes = (args.mode,)
    data = dict(
        dataset=DATASET,
        action=args.action,
        kicad=kicad_version(),
        source=SOURCES["stm32"]["commit"],
        model=(args.model or DEFAULT_MODEL) if model else None,
        inputs={},
        controls={},
        cases=[],
    )
    root = workspace(args.out)
    prepare(root, "stm32", args.cache)
    path = root / "before.kicad_pcb"
    pristine = stabilize_import(path)
    for p in inputs(root, tasks, read_board(path), pristine):
        key = p.task.id
        data["inputs"][key] = dict(brief=asdict(p.task), observation=p.observe(), initial=p.initial)
        if args.action == "verify":
            data["controls"][key] = controls(p, root / key)
            persist(root, data)
            print(f"{key} · positive and negative verified", flush=True)
            continue
        same_input = not prior or json.loads(json.dumps(data["inputs"][key])) == expected[key]
        for mode in prior.get(key, modes):
            folder = root / key / mode
            folder.mkdir(parents=True)
            if prior:
                row = replay(p, folder, prior[key][mode])
                row["match"] &= same_input
            else:
                outcome = await execute(folder, p, mode, model if mode == "agent" else None)
                row = result(p, mode, *outcome)
            data["cases"].append(row)
            persist(root, data)
            print(
                f"{key} · {mode} · {len(row['attempts'])} decisions · {row['outcome']} · {row['score']}"
                + (f" · {row['error']}" if row["error"] else ""),
                flush=True,
            )
    if args.action == "verify":
        return 0
    from .report import render

    render(root, data)
    print(f"Report: {(root / 'index.html').as_uri()}")
    if prior:
        matched = sum(r["match"] for r in data["cases"])
        print(f"Matched {matched}/{len(data['cases'])} work order results")
        return int(matched != len(data["cases"]))
    return 2 if any(r["error"] for r in data["cases"]) else 0


def main(args):
    return asyncio.run(run(args))
