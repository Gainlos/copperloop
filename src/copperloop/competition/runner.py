"""CLI experiments, exhaustive calibration and strict order replay."""

import asyncio
import json
from itertools import permutations
from pathlib import Path
from statistics import mean

from ..benchmark.runner import workspace
from ..board import read_board
from ..models import DEFAULT_MODEL, live_model
from ..real.edit import prepare
from ..real.sources import DEFAULT_CACHE, SOURCES
from ..routing.board import stabilize_import
from ..trial import kicad_version
from .controller import BASELINES, execute
from .engine import GROUPS, LIMIT, Router
from .verifier import calibrate

DATASET = "competition-0.5.1"
MODES = (*BASELINES, "agent")


def arguments(cmd):
    parser = cmd.add_parser("compete", help="Evaluate shared-channel net ordering and rip-up")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "verify", "run", "replay"):
        item = sub.add_parser(action)
        if action == "replay":
            item.add_argument("summary", type=Path)
        else:
            item.add_argument("--case", choices=GROUPS, action="append", default=[])
        if action != "list":
            item.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
            item.add_argument("--out", type=Path, default=Path("runs"))
        if action == "run":
            item.add_argument("--mode", choices=(*MODES, "all"), default="all")
            item.add_argument("--live", action="store_true", help="Include the live model policy")
            item.add_argument("--model", help=f"Live model, default {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Read local dsh key. Requires --live"
            )


def result(group, mode, attempts, error=None, usage=None):
    last = attempts[-1]["grade"] if attempts else {}
    first = attempts[0]["grade"] if attempts else {}
    passed = bool(last.get("passed") and not error)
    return dict(
        case=group.id,
        mode=mode,
        passed=passed,
        first_pass=bool(first.get("passed")),
        score=last["score"] if passed else 0,
        connected=last.get("connected", 0),
        total=len(group.signals),
        ripups=sum(len(a["ripped"]) for a in attempts),
        searches=sum(len(a["order"]) for a in attempts),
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
        usage = [r["usage"] for r in items if r["usage"]]
        stats[mode] = dict(
            tasks=len(items),
            errors=sum(bool(r["error"]) for r in items),
            **{
                k: sum(r[k] for r in items)
                for k in ("first_pass", "passed", "ripups", "searches", "connected", "total")
            },
            recovered=sum(r["passed"] and not r["first_pass"] for r in items),
            rounds=sum(len(r["attempts"]) for r in items),
            mean_score=round(mean(r["score"] for r in items), 3),
            **{
                k: round(sum(u[k] for u in usage), 2)
                if usage and all(u[k] is not None for u in usage)
                else None
                for k in (
                    "elapsed_seconds",
                    "requests",
                    "tool_calls",
                    "input_tokens",
                    "output_tokens",
                )
            },
        )
    return stats


def audit(root, v):
    """Enumerate only for the offline evaluator. These outcomes never enter a planner."""
    rows = []
    for i, order in enumerate(permutations(v.group.signals), 1):
        proposal = Router(v.base, v.group).submit(list(order))
        grade = v.measure(root / v.group.id / f"{i:02}", proposal, {})["grade"]
        rows.append(
            dict(
                order=order,
                blocked=list(proposal["conflicts"]),
                score=grade["score"],
                errors=grade["errors"],
                unconnected=grade["unconnected"],
                passed=grade["passed"],
            )
        )
    passed = sum(row["passed"] for row in rows)
    if not 0 < passed < len(rows) or any(
        row["errors"] or row["unconnected"] != len(row["blocked"]) for row in rows
    ):
        raise ValueError(f"{v.group.id} failed competition calibration")
    print(f"{v.group.id} · {passed}/{len(rows)} orders pass", flush=True)
    return dict(passed=passed, total=len(rows), orders=rows)


def load_replay(path):
    try:
        data = json.loads(path.read_bytes())
        if data["dataset"] != DATASET or data["source"] != SOURCES["stm32"]["commit"]:
            raise ValueError("Expected a pinned v0.5.1 competition summary")
        rows = data["cases"]
        if not 1 <= len(rows) <= len(GROUPS) * len(MODES):
            raise ValueError("No completed competition cases")
        seen = set()
        for r in rows:
            key = r["case"], r["mode"]
            if (
                key in seen
                or key[0] not in GROUPS
                or key[1] not in MODES
                or r["error"]
                or not 1 <= len(r["attempts"]) <= (1 if key[1] in ("fixed", "longest") else LIMIT)
            ):
                raise ValueError("Expected unique completed case/mode pairs")
            seen.add(key)
            for a in r["attempts"]:
                if not isinstance(a["order"], list) or not all(
                    isinstance(n, str) for n in a["order"]
                ):
                    raise ValueError("Invalid recorded order")
        return rows
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed competition summary") from exc


def replay(folder, v, prior):
    """Only feed net names to a fresh solver. Never write caller-provided geometry."""
    router = Router(v.base, v.group)
    attempts = []
    for i, record in enumerate(prior["attempts"], 1):
        if attempts and attempts[-1]["grade"]["passed"]:
            raise ValueError("Found submissions after a passed grade")
        previous = attempts[-1]["paths"] if attempts else {}
        proposal = router.submit(record["order"])
        attempts.append(v.measure(folder / f"{i:02}", proposal, previous))
    row = result(v.group, prior["mode"], attempts)
    row["match"] = all(row[k] == prior.get(k) for k in row if k != "usage")
    return row


def persist(root, summary):
    summary["metrics"] = aggregate(summary["cases"])
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


async def run(args):
    model = None
    prior = {}
    if args.action == "replay":
        for row in load_replay(args.summary):
            prior.setdefault(row["case"], {})[row["mode"]] = row
        ids = list(prior)
    else:
        ids = list(dict.fromkeys(args.case)) or list(GROUPS)
    if args.action == "list":
        for key in ids:
            print(f"{key} · {', '.join(GROUPS[key].signals)}")
        return 0
    modes = BASELINES
    if args.action == "run":
        if not args.live and (args.dsh or args.model or args.mode == "agent"):
            raise ValueError("Add --live for model access")
        if args.live:
            if args.mode not in ("all", "agent"):
                raise ValueError("Use --mode all or agent with --live")
            model = live_model(args.model or DEFAULT_MODEL, dsh=args.dsh)
            modes = MODES
        if args.mode != "all":
            modes = (args.mode,)
    summary = dict(
        dataset=DATASET,
        source=SOURCES["stm32"]["commit"],
        kicad=kicad_version(),
        model=(args.model or DEFAULT_MODEL) if model else None,
        action=args.action,
        controls={},
        calibration={},
        cases=[],
    )
    root = workspace(args.out)
    prepare(root, "stm32", args.cache)
    pristine = stabilize_import(root / "before.kicad_pcb")
    ref = read_board(root / "before.kicad_pcb")
    for key in ids:
        group = GROUPS[key]
        v, ctrl = calibrate(root, group, ref, pristine)
        summary["controls"][key] = ctrl
        if args.action == "verify":
            summary["calibration"][key] = audit(root, v)
            persist(root, summary)
            continue
        for mode in prior.get(key, modes):
            folder = root / key / mode
            folder.mkdir(parents=True)
            if prior:
                row = replay(folder, v, prior[key][mode])
            else:
                outcome = await execute(folder, v, mode, model if mode == "agent" else None)
                row = result(group, mode, *outcome)
            summary["cases"].append(row)
            persist(root, summary)
            print(
                f"{key} · {mode} · {row['connected']}/{row['total']} · {len(row['attempts'])} rounds · {row['score']} points"
                + (f" · {row['error']}" if row["error"] else ""),
                flush=True,
            )
    if args.action == "verify":
        return 0
    from .report import render

    render(root, summary)
    print(f"Report: {(root / 'index.html').as_uri()}")
    if prior:
        matches = sum(r["match"] for r in summary["cases"])
        print(f"Matched {matches}/{len(summary['cases'])} competition results")
        return int(matches != len(summary["cases"]))
    return 2 if any(r["error"] for r in summary["cases"]) else 0


def main(args):
    return asyncio.run(run(args))
