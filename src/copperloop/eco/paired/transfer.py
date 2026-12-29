"""Frozen E10 search policy on FLIGHT and ORBIT. The two boards never share state."""

import json
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

from ...benchmark.runner import workspace
from ...models import live_model
from ...trial import kicad_version
from ..report import render
from ..runner import write
from . import study
from .orders import PAIRS
from .planner import won
from .report import audit_view, passed, require
from .runner import export, replay_case

PROTOCOL = "eco-transfer-0.7.7"
TARGETS = ("E11", "E12")
FILES = ("orders", "engine", "verifier", "search", "planner", "server", "team")


def fingerprint():
    return {
        k: sha256(
            Path(__file__).with_name(k + ".py").read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for k in FILES
    }


def slots(n):
    for i, goal in enumerate(study.GOALS, 1):
        yield "solver", i, goal
    for i in range(1, n + 1):
        yield "adaptive", i, None


def design(keys, n):
    source = study.design(n)
    return dict(
        cases=keys,
        repeats=n,
        limits=source["limits"],
        instructions=source["instructions"]["adaptive"],
        policy_files=fingerprint(),
        schedule=[list(s) for s in slots(n)],
        handoff="repeat first proposal and goal, then follow advice until pass or slot four",
    )


def run(root, args):
    if args.live:
        if not re.fullmatch(r"deepseek:[\w.\-]+", args.model):
            raise ValueError("Expected deepseek:MODEL")
        live_model(args.model, dsh=args.dsh)
    n = args.repeats if args.live else 0
    keys = list(dict.fromkeys(args.cases or TARGETS))
    data = dict(
        protocol=PROTOCOL,
        kicad=kicad_version(),
        model=args.model if n else None,
        design=design(keys, n),
        cases={
            k: dict(view=export(root / k, PAIRS[k], args.cache)[1], rows=[], handoff=[])
            for k in keys
        },
    )
    write(root / "design.json", data)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [
            (k, pool.submit(study.session, root / k, *slot, data["model"], args.dsh))
            for slot in slots(n)
            for k in keys
        ]
        for k, job in jobs:
            data["cases"][k]["rows"].append(job.result())
    write(root / "primary.json", data)
    if n:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            branches = [
                (k, pool.submit(study.session, root / k, "handoff", i, goal, None, False, first))
                for k in keys
                for i, goal, first in study.seeds(data["cases"][k])
            ]
            for k, job in branches:
                data["cases"][k]["handoff"].append(job.result())
    write(root / "summary.json", data)
    return data


def compare(case):
    original = [r for r in case["rows"] if r["arm"] == "adaptive"]
    by_number = {r["repeat"]: r for r in original}
    transitions = Counter()
    starts = set()
    paths = []
    for branch in case["handoff"]:
        r = by_number[branch["repeat"]]
        before, after = passed(r), passed(branch)
        label = ("both" if after else "lost") if before else ("rescued" if after else "neither")
        transitions[label] += 1
        c = r["probes"][0]["search"]["goal"]
        first = r["attempts"][0]["proposal"]
        starts.add((c, json.dumps(first, sort_keys=True)))
        divergence = next(
            (
                i + 1
                for i, (a, b) in enumerate(zip(r["attempts"], branch["attempts"], strict=False))
                if a["proposal"] != b["proposal"]
            ),
            None,
        )
        paths.append(dict(repeat=r["repeat"], goal=c, outcome=label, diverged_at=divergence))
    return dict(
        pairs=paths,
        distinct_starts=len(starts),
        unpaired=len(original) - len(paths),
        **{k: transitions[k] for k in ("both", "rescued", "lost", "neither")},
    )


def board_stats(case):
    return dict(
        adaptive=study.metrics([r for r in case["rows"] if r["arm"] == "adaptive"]),
        solver=study.metrics([r for r in case["rows"] if r["arm"] == "solver"]),
        handoff=study.metrics(case["handoff"]),
    )


def audit(data):
    try:
        plan = data["design"]
        keys, n = plan["cases"], plan["repeats"]
        require(
            data["protocol"] == PROTOCOL
            and keys
            and len(keys) == len(set(keys))
            and set(keys) == set(data["cases"]) <= set(TARGETS),
            "transfer cases",
        )
        require(
            type(n) is int and n in (0, *range(2, 9)) and plan == design(keys, n), "transfer design"
        )
        require(
            (not n and data["model"] is None)
            or (n and re.fullmatch(r"deepseek:[\w.\-]+", data["model"])),
            "model",
        )
        boards = {}
        for key in keys:
            case = data["cases"][key]
            view = case["view"]
            audit_view(view, PAIRS[key])
            batches = {}
            for row, slot in zip(case["rows"], slots(n), strict=True):
                study.validate_session(row, view, slot, batches)
            originals = {r["repeat"]: r for r in case["rows"] if r["arm"] == "adaptive"}
            for row, (i, goal, first) in zip(case["handoff"], study.seeds(case), strict=True):
                study.validate_session(row, view, ("handoff", i, goal), batches, first)
                source = originals[i]
                require(
                    row["probes"] == source["probes"]
                    and row["attempts"][0] == source["attempts"][0],
                    "mismatched start",
                )
            boards[key] = dict(arms=board_stats(case), paired=compare(case))
        merged = {
            section: [r for k in keys for r in data["cases"][k][section]]
            for section in ("rows", "handoff")
        }
        return dict(
            boards=boards,
            totals=board_stats(merged),
            paired={
                label: sum(x["paired"][label] for x in boards.values())
                for label in ("both", "lost", "rescued", "neither", "unpaired", "distinct_starts")
            },
        )
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed transfer archive") from exc


def report(root, data, stats):
    for key, case in data["cases"].items():
        folder = root / key
        folder.mkdir(exist_ok=True)
        info = stats["boards"][key]["arms"]
        render(
            folder,
            dict(
                **case, stats=info, design=data["design"], model=data["model"], kicad=data["kicad"]
            ),
            info,
            "search.html",
        )
    overview = dict(
        stats=stats,
        model=data["model"],
        kicad=data["kicad"],
        plots={
            k: dict(
                view=c["view"],
                trial=next(
                    (
                        t
                        for arm in ("adaptive", "handoff", "solver")
                        for r in c["rows"] + c["handoff"]
                        if r["arm"] == arm
                        for t in r["attempts"]
                        if won(t)
                    ),
                    None,
                ),
            )
            for k, c in data["cases"].items()
        },
    )
    render(root, overview, stats, "transfer.html")


def main(args, prior):
    root = workspace(args.out)
    data = prior or run(root, args)
    stats = audit(data)
    if args.action == "replay":
        with ProcessPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(
                    replay_case,
                    root / k,
                    k,
                    c["view"],
                    dict(sweep=[], copy=None),
                    c["rows"] + c["handoff"],
                    args.cache,
                )
                for k, c in data["cases"].items()
            ]
            for job in jobs:
                job.result()
        write(root / "summary.json", data)
    report(root, data, stats)
    return int(
        not prior
        and any(r["error"] for c in data["cases"].values() for r in c["rows"] + c["handoff"])
    )
