"""Calibrate, compare and remeasure the frozen L1–L4 tasks."""

import asyncio
import json
from pathlib import Path
from statistics import mean

from ..benchmark.runner import workspace
from ..board import read_board
from ..models import DEFAULT_MODEL, live_model
from ..real.edit import prepare
from ..real.sources import DEFAULT_CACHE, SOURCES
from ..trial import kicad_version
from .agent import LIMIT, attempt, execute
from .board import CASES, disconnect, stabilize_import
from .grade import Verifier
from .search import Policy, solve

DATASET = "routing-0.5.0"
MODES = ("direct", "astar")


def arguments(cmd):
    parser = cmd.add_parser("route", help="Compare routing policies on fixed-placement STM32 tasks")
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "verify", "run", "replay"):
        item = actions.add_parser(action)
        if action == "replay":
            item.add_argument(
                "summary", type=Path, help="Recheck recorded paths without model access"
            )
        else:
            item.add_argument("--case", choices=CASES, action="append", default=[])
        if action != "list":
            item.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
            item.add_argument("--out", type=Path, default=Path("runs"))
        if action == "run":
            item.add_argument("--mode", choices=(*MODES, "both"), default="both")
            item.add_argument(
                "--live", action="store_true", help="Use the live model instead of offline controls"
            )
            item.add_argument("--model", help=f"Requires --live. Default {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Read local DeepSeek key. Requires --live."
            )


def calibrate(root, case, pristine):
    reference = root / "before.kicad_pcb"
    source = root / f"{case.level}.kicad_pcb"
    report = disconnect(reference, source, case)
    verifier = Verifier(source, reference, case)
    original = verifier.grade(read_board(reference), pristine)
    broken = verifier.grade(read_board(source), report)
    if (
        not original["passed"]
        or original["score"] != 100
        or broken["score"]
        or broken["checks"]["connected"]
    ):
        raise ValueError(f"{case.level} calibration failed")
    return source, verifier, dict(reference=original, broken=broken)


def result(level, mode, outcome):
    rounds = outcome["attempts"]
    final = rounds[-1].get("grade", {}) if rounds else {}
    return dict(
        level=level,
        mode=mode,
        passed=bool(final.get("passed") and not outcome["error"]),
        score=0 if outcome["error"] else final.get("score", 0),
        **outcome,
    )


def aggregate(rows):
    stats = {}
    for mode in MODES:
        selected = [r for r in rows if r["mode"] == mode]
        if not selected:
            continue
        usage = [r["usage"] for r in selected if r.get("usage")]
        passed = sum(r["passed"] for r in selected)
        stats[mode] = dict(
            tasks=len(selected),
            passed=passed,
            success_rate=round(passed / len(selected), 4),
            mean_score=round(mean(r["score"] for r in selected), 3),
            errors=sum(bool(r["error"]) for r in selected),
            submissions=sum(len(r["attempts"]) for r in selected),
            recovered=sum(r["passed"] and len(r["attempts"]) > 1 for r in selected),
            **{
                k: round(sum(u[k] for u in usage), 2)
                if usage and all(u[k] is not None for u in usage)
                else None
                for k in (
                    "requests",
                    "tool_calls",
                    "input_tokens",
                    "output_tokens",
                    "elapsed_seconds",
                )
            },
        )
    return stats


def persist(root, summary):
    summary["metrics"] = aggregate(summary["cases"])
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def load_replay(path):
    data = json.loads(path.read_bytes())
    if (
        data["dataset"] != DATASET
        or data.get("source") != SOURCES["stm32"]["commit"]
        or not 1 <= len(data["cases"]) <= len(CASES) * len(MODES)
    ):
        raise ValueError("Expected a v0.5 routing run")
    seen = set()
    for row in data["cases"]:
        key = row["level"], row["mode"]
        if (
            key[0] not in CASES
            or key[1] not in MODES
            or key in seen
            or not 1 <= len(row["attempts"]) <= LIMIT
        ):
            raise ValueError("Unknown, empty or repeated routing task")
        seen.add(key)
        row["stable_ids"] = data.get("object_ids") == "stable-v1"
        if row.get("error"):
            raise ValueError("Replay requires finished runs without execution errors")
        for record in row["attempts"]:
            if "paths" not in record and not ("policy" in record and row["mode"] == "astar"):
                raise ValueError("Missing submission evidence")
            if ("rejected" in record) == ("grade" in record):
                raise ValueError("Expected one measurement or rejection per submission")
            if "grade" in record and (
                not isinstance(record["grade"], dict)
                or not isinstance(record["grade"].get("copper"), dict)
                or type(record["grade"].get("errors")) is not int
                or record["grade"]["errors"] < 0
            ):
                raise ValueError("Expected a routing grade")
    return data["cases"]


def replay(row, source, folder, verifier):
    records = []
    match = True
    differences = []
    for n, prior in enumerate(row["attempts"], 1):
        path = folder / f"{n:02}"
        path.mkdir()
        if "paths" in prior:
            record = attempt(source, path, verifier, {"paths": prior["paths"]})
        else:
            policy = Policy.model_validate(prior["policy"])
            try:
                solve(verifier.scene, policy)
            except ValueError as exc:
                record = {"policy": policy.model_dump(), "rejected": str(exc)}
            else:
                raise ValueError("Previously rejected policy is now routable")
        records.append(record)
        if "rejected" in record or "rejected" in prior:
            match &= record.get("rejected") == prior.get("rejected")
            continue
        actual = record["grade"]
        expected = prior["grade"]
        if actual["errors"] != expected.get("errors"):
            differences.append(
                {"attempt": n, "recorded": expected.get("errors"), "replayed": actual["errors"]}
            )
            # Legacy imports randomized UUIDs. Report positive count drift separately.
            match &= not row["stable_ids"] and actual["errors"] > 0 and expected["errors"] > 0
        for key in ("tracks", "vias"):
            match &= sorted(actual["copper"][key], key=str) == sorted(
                expected.get("copper", {}).get(key, []), key=str
            )
        for k in (
            "checks",
            "unconnected",
            "metrics",
            "score",
            "passed",
            "pin_pairs",
            "points",
            "diagnostic",
            "clearance",
        ):
            match &= record["grade"][k] == prior["grade"].get(k)
        if record["grade"]["passed"] and n != len(row["attempts"]):
            match = False
    current = result(row["level"], row["mode"], dict(attempts=records, error=None, usage=None))
    current["drc_count_differences"] = differences
    current["match"] = (
        match and current["passed"] == row.get("passed") and current["score"] == row.get("score")
    )
    return current


def run(args):
    return asyncio.run(evaluate_suite(args))


async def evaluate_suite(args):
    prior = None
    model = None
    planner = "offline"
    if args.action == "replay":
        try:
            prior = load_replay(args.summary)
        except (TypeError, KeyError) as exc:
            raise ValueError("Malformed routing summary") from exc
        levels = list(dict.fromkeys(row["level"] for row in prior))
        planner = "geometry replay"
    else:
        levels = list(dict.fromkeys(args.case)) or list(CASES)
    if args.action == "list":
        for key in levels:
            c = CASES[key]
            print(f"{key} · {c.signal} · {c.objective} · {c.width} mm")
        return 0
    if args.action == "run":
        if not args.live and (args.model or args.dsh):
            raise ValueError("Set --live to authorize model access on pinned routing cases")
        if args.live:
            planner = args.model or DEFAULT_MODEL
            model = live_model(planner, dsh=args.dsh)
    summary = dict(
        dataset=DATASET,
        object_ids="stable-v1",
        kicad=kicad_version(),
        source=SOURCES["stm32"]["commit"],
        planner=planner,
        budget=LIMIT,
        controls={},
        cases=[],
    )
    root = workspace(args.out)
    prepare(root, "stm32", args.cache)
    pristine = stabilize_import(root / "before.kicad_pcb")
    for level in levels:
        case = CASES[level]
        source, verifier, control = calibrate(root, case, pristine)
        summary["controls"][level] = control
        print(f"{level} {case.signal} · original 100 · removed 0", flush=True)
        if args.action == "verify":
            continue
        modes = (
            [r["mode"] for r in prior if r["level"] == level]
            if prior
            else MODES
            if args.mode == "both"
            else [args.mode]
        )
        for mode in modes:
            folder = root / level / mode
            folder.mkdir(parents=True)
            if prior:
                row = next(r for r in prior if r["level"] == level and r["mode"] == mode)
                measured = replay(row, source, folder, verifier)
            else:
                outcome = await execute(source, folder, verifier, mode, model)
                measured = result(level, mode, outcome)
            summary["cases"].append(measured)
            persist(root, summary)
            print(
                f"  {mode} · {len(measured['attempts'])} submissions · {measured['score']} points"
                + (f" · {measured['error']}" if measured["error"] else ""),
                flush=True,
            )
    persist(root, summary)
    if args.action == "verify":
        return 0
    from .report import render

    render(root, summary)
    print(f"Report: {(root / 'index.html').as_uri()}")
    if any(r["error"] for r in summary["cases"]):
        return 2
    if prior:
        matched = sum(r["match"] for r in summary["cases"])
        drift = sum(len(r["drc_count_differences"]) for r in summary["cases"])
        print(
            f"Matched {matched}/{len(prior)} routing results · DRC count differences on {drift} failed attempts"
        )
        return int(matched != len(prior))
    return 0
