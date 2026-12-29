"""Shared execution and replay for blocked ECO studies, including the 2 × 2 skill trial."""

import asyncio
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from ..benchmark.runner import workspace
from ..models import live_model
from ..trial import kicad_version
from .actions import LIMIT, Decision, feedback, passed
from .dataset import ORDERS, VERSION
from .guard import REJECTED, rejection_reply
from .planner import INSTRUCTIONS, execute, prepare, submit
from .runner import write

PROTOCOL = "eco-ablation-0.7.2"
ARMS = ("base", "feedback", "skill", "both")
SKILL = Path(__file__).with_name("eco_skill.md").read_text(encoding="utf-8")
COMMON = INSTRUCTIONS.replace("examine the measurements and change", "reconsider and change")


def detailed(arm):
    return arm in ("feedback", "both")


def instructions(arm):
    return COMMON + ("\n\n" + SKILL if arm in ("skill", "both") else "")


def design(keys, repeats):
    return dict(
        cases=keys,
        repeats=repeats,
        arms=list(ARMS),
        limit=LIMIT,
        common=COMMON,
        skill=SKILL,
    )


def schedule(keys, repeats, arms=ARMS):
    """Rotate the conditions through launch slots within each case block."""
    for number in range(1, repeats + 1):
        for index, key in enumerate(keys):
            for slot in range(len(arms)):
                yield key, number, arms[(index + number - 1 + slot) % len(arms)]


def reply(trial, index, arm):
    if trial["issue"] == REJECTED:
        return rejection_reply(trial, LIMIT - index)
    info = feedback(trial, 0 if passed(trial) else LIMIT - index)
    if detailed(arm):
        return info
    return {k: info[k] for k in ("passed", "remaining")}


def location(root, key, number, arm):
    return root / key / f"r{number:02}" / arm


def initialize(identifier, dsh):
    global loop, model
    loop = asyncio.Runner()
    model = live_model(identifier, dsh=dsh)


def session(root, key, number, arm, options):
    folder = location(root, key, number, arm)
    folder.mkdir(parents=True)
    view = json.loads((root / key / "observation.json").read_bytes())
    write(folder / "observation.json", view)
    attempts, error, usage = loop.run(
        execute(
            folder,
            root / key / "before.kicad_pcb",
            ORDERS[key],
            view,
            model,
            **options,
        )
    )
    trace = json.loads((folder / "trace.json").read_bytes())
    replies = [
        event["result"]
        for event in trace
        if event["tool"] == "submit_eco"
        and event.get("outcome") == "success"
        and isinstance(event["result"], dict)
        and "passed" in event["result"]
    ]
    if replies != [
        reply(t, i, "feedback" if options["diagnostics"] else "base")
        for i, t in enumerate(attempts, 2 if "handoff" in options else 1)
    ]:
        raise ValueError(f"Tool feedback mismatch on {key} {number} {arm}")
    row = dict(
        case=key,
        repeat=number,
        arm=arm,
        attempts=attempts,
        replies=replies,
        error=error,
        usage=usage,
    )
    if "preflight" in options:
        from .geometry_study import collect

        row["checks"] = collect(trace, view, options["preflight"], attempts)
    write(folder / "result.json", row)
    return row


def inputs(root, keys, cache, *, repair=False):
    cases = {}
    for key in keys:
        _, view = prepare(root / key, ORDERS[key], cache)
        cases[key] = dict(order=ORDERS[key].public(), observation=view)
        if repair:
            from .handoff import prepare_handoffs

            cases[key]["handoffs"] = prepare_handoffs(root / key, key, view)
    return cases


def run(root, args):
    if not args.model.startswith("deepseek:"):
        raise ValueError("ECO study requires deepseek:MODEL_NAME")
    live_model(args.model, dsh=args.dsh)
    repair = args.action == "guard" and args.repair
    if repair:
        from .handoff import ORIGINS, context, repair_design

    keys = list(dict.fromkeys(args.cases or (ORIGINS if repair else ORDERS)))
    if args.action in ("preflight", "guard"):
        if args.action == "guard":
            from . import guard_study as experiment
        else:
            from . import geometry_study as experiment

        protocol = experiment.PROTOCOL
        plan = (repair_design if repair else experiment.design)(keys, args.repeats)
        policies = {arm: experiment.options(arm) for arm in experiment.ARMS}
    else:
        protocol = PROTOCOL
        plan = design(keys, args.repeats)
        policies = {
            arm: dict(diagnostics=detailed(arm), instructions=instructions(arm)) for arm in ARMS
        }
    data = dict(
        protocol=protocol,
        dataset=VERSION,
        kicad=kicad_version(),
        model=args.model,
        design=plan,
        cases=inputs(root, keys, args.cache, repair=repair),
        rows=[],
    )
    write(root / "design.json", data)
    tasks = list(schedule(keys, args.repeats, plan["arms"]))
    print(f"{len(tasks)} sessions, {args.jobs} workers", flush=True)
    with ProcessPoolExecutor(
        max_workers=args.jobs, initializer=initialize, initargs=(args.model, args.dsh)
    ) as pool:
        futures = []
        for key, number, arm in tasks:
            options = policies[arm].copy()
            if repair:
                options["handoff"] = context(data["cases"][key]["handoffs"][arm])
            futures.append(pool.submit(session, root, key, number, arm, options))
        for i, future in enumerate(futures, 1):
            row = future.result()
            data["rows"].append(row)
            score = bool(row["attempts"] and passed(row["attempts"][-1]))
            print(
                f"{i}/{len(tasks)}",
                row["case"],
                row["repeat"],
                row["arm"],
                len(row["attempts"]),
                score,
                row["error"],
                flush=True,
            )
    write(root / "summary.json", data)
    return data


def replay_case(root, key, rows):
    """Re-measure each distinct ordered decision once per fixed input."""
    measured = {}
    for row in rows:
        for t in row["attempts"]:
            # The audit recomputes every rejection from the observation. Replay
            # verifies that observation against KiCad before reaching this point.
            if t["issue"] == REJECTED:
                continue
            choice = Decision.model_validate(t["decision"])
            identity = choice.model_dump_json()
            if identity not in measured:
                folder = root / key / f"decision-{len(measured) + 1:02}"
                folder.mkdir()
                attempts = []
                submit(folder, root / key / "before.kicad_pcb", ORDERS[key], attempts, choice)
                measured[identity] = attempts[0]
            if measured[identity] != t:
                raise ValueError(f"{key} measured replay mismatch")
    return len(measured)


def replay(root, data, cache):
    keys = data["design"]["cases"]
    if inputs(root, keys, cache, repair="handoffs" in data["design"]) != data["cases"]:
        raise ValueError("ECO reference observation changed")
    with ProcessPoolExecutor(max_workers=min(4, len(keys))) as pool:
        jobs = {
            key: pool.submit(replay_case, root, key, [r for r in data["rows"] if r["case"] == key])
            for key in keys
        }
        for k, job in jobs.items():
            print(k, job.result(), "distinct decisions matched", flush=True)
    write(root / "summary.json", data)


def main(args, data):
    root = workspace(args.out)
    if args.action in ("study", "preflight", "guard"):
        data = run(root, args)
    if data["protocol"] == PROTOCOL:
        from .study_report import report
    elif data["protocol"] == "eco-guard-0.7.4":
        from .guard_report import report
    else:
        from .geometry_report import report

    if args.action == "replay":
        report(root, data, validate_only=True)
        replay(root, data, args.cache)
    report(root, data)
    return int(
        args.action in ("study", "preflight", "guard") and any(row["error"] for row in data["rows"])
    )
