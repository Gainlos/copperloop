"""Paired ECO calibration, live inference, blind board grading and physical replay."""

import asyncio
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations

from ...benchmark.runner import workspace
from ...board import read_board
from ...models import live_model
from ...placement.board import current
from ...trial import kicad_version
from ..runner import prepare_source, write
from .engine import observe
from .orders import LIMIT, PAIRS, PROTOCOL, Proposal, Sites
from .planner import execute, feedback, instructions, measure, probe, won
from .protocols import ALL_PAIRS
from .verifier import grade

# Host-only calibration witnesses. Never sent to the agent solving the same board.
CONTROLS = {"E10": ([2, 5], [-1, -2]), "E11": ([-1, -5], [0, -4]), "E12": ([-5, -3], [0, -4])}
SOURCE = "E10"


def example():
    a, b = CONTROLS[SOURCE]
    return dict(a=a, b=b, order=[1, 2, 3, 4])


def design(keys, repeats):
    return dict(
        cases=keys,
        repeats=repeats,
        source=SOURCE,
        example=example(),
        cold=instructions(None),
        transfer=instructions(example()),
    )


def conditions(key):
    return ("cold",) if key == SOURCE else ("cold", "transfer")


def schedule(keys, repeats):
    for k in range(1, repeats + 1):
        for i, key in enumerate(keys):
            arms = conditions(key)
            for arm in arms if (k + i) % 2 else reversed(arms):
                yield key, k, arm


def export(folder, order, cache):
    folder.mkdir(exist_ok=True)
    before, root = prepare_source(order, folder, cache)
    if current(root, order.placement) != order.placement.initial():
        raise ValueError("Unexpected starting placements")
    view = observe(root, order)
    write(folder / "order.json", view["order"])
    write(folder / "observation.json", view)
    return before, view


def calibrate(folder, key):
    order = PAIRS[key]
    before = folder / "before.kicad_pcb"
    root = read_board(before)
    a, b = CONTROLS[key]
    controls = []
    for seq in permutations(range(1, 5)):
        p = Proposal(a=a, b=b, order=list(seq))
        controls.append(
            measure(root, before, order, folder / "controls" / "".join(map(str, seq)), p)
        )
    transplant = None
    if key != SOURCE:
        transplant = measure(root, before, order, folder / "copy-source", Proposal(**example()))
    if not won(controls[0]):
        raise ValueError(f"Calibration witness failed on {key}")
    print(key, sum(map(won, controls)), "/ 24 permutations passed", flush=True)
    return dict(sweep=controls, copy=transplant)


def start(identifier, dsh):
    global model, loop
    model = live_model(identifier, dsh=dsh)
    loop = asyncio.Runner()


def session(root, key, repeat, arm):
    folder = root / key / f"r{repeat:02}" / arm
    folder.mkdir(parents=True)
    view = json.loads((root / key / "observation.json").read_bytes())
    result = loop.run(
        execute(
            folder,
            root / key / "before.kicad_pcb",
            view,
            model,
            example() if arm == "transfer" else None,
        )
    )
    row = dict(case=key, repeat=repeat, arm=arm, **result)
    write(folder / "result.json", row)
    print(
        key,
        repeat,
        arm,
        len(row["attempts"]),
        any(map(won, row["attempts"])),
        row["error"],
        flush=True,
    )
    return row


def run(root, args):
    if args.live:
        if not args.model.startswith("deepseek:"):
            raise ValueError("Expected deepseek:MODEL")
        live_model(args.model, dsh=args.dsh)
    keys = list(dict.fromkeys(args.cases or PAIRS))
    repeats = args.repeats if args.live else 0
    views = {k: export(root / k, PAIRS[k], args.cache)[1] for k in keys}
    data = dict(
        protocol=PROTOCOL,
        model=args.model if args.live else None,
        kicad=kicad_version(),
        design=design(keys, repeats),
        cases=views,
        controls={},
        rows=[],
    )
    write(root / "design.json", data)
    with ProcessPoolExecutor(
        max_workers=args.jobs,
        initializer=start if args.live else None,
        initargs=(args.model, args.dsh) if args.live else (),
    ) as pool:
        runs = [pool.submit(session, root, *t) for t in schedule(keys, repeats)]
        controls = {k: pool.submit(calibrate, root / k, k) for k in keys}
        data["rows"] = [job.result() for job in runs]
        data["controls"] = {k: job.result() for k, job in controls.items()}
    return data


def replay_case(folder, key, view, controls, rows, cache):
    order = ALL_PAIRS[key]
    before, actual = export(folder, order, cache)
    if actual != view:
        raise ValueError(f"{key} changed input")
    root = read_board(before)
    trials = list(controls["sweep"])
    if controls["copy"]:
        trials.append(controls["copy"])
    for row in rows:
        trials.extend(row["attempts"])
        for check in row["probes"]:
            if (
                probe(root, order, [Sites.model_validate(s) for s in check["sites"]])
                != check["reply"]
            ):
                raise ValueError("Changed probe result")
    measured = {}
    for t in trials:
        p = Proposal.model_validate(t["proposal"])
        code = p.model_dump_json()
        if code not in measured:
            measured[code] = measure(
                root, before, order, folder / f"trial-{len(measured) + 1:03}", p
            )
        if measured[code] != t:
            raise ValueError(f"{key} replay mismatch for {code}")
    print(key, len(measured), "distinct decisions matched", len(trials), "trials", flush=True)


def practice(folder, before, view, lines):
    """Use the agent's inspection, probe and proposal budgets without a model or controls."""
    order = ALL_PAIRS[view["order"]["id"]]
    root = read_board(before)
    print(json.dumps(view, ensure_ascii=False), flush=True)
    print(
        "Send one JSON proposal per line (a, b, order). Optional first line: array of 1–6 sites (a, b).",
        flush=True,
    )
    seen = set()
    probed = False
    for line in lines:
        try:
            item = json.loads(line)
            if isinstance(item, list):
                if probed or seen or not 1 <= len(item) <= 6:
                    raise ValueError("One optional probe of 1–6 sites before the first proposal")
                result = probe(root, order, [Sites.model_validate(s) for s in item])
                write(folder / "probe.json", dict(sites=item, reply=result))
                probed = True
                print(json.dumps(result), flush=True)
                continue
            proposal = Proposal.model_validate(item)
            code = proposal.model_dump_json()
            if code in seen:
                raise ValueError("Repeat proposal")
        except ValueError as exc:
            print(f"Rejected input: {exc}", file=sys.stderr, flush=True)
            continue
        seen.add(code)
        trial = measure(root, before, order, folder / f"{len(seen):02}", proposal)
        result = feedback(trial, LIMIT - len(seen))
        print(json.dumps(result), flush=True)
        if not result["remaining"]:
            return int(not result["passed"])
    return 1


def main(args, prior):
    root = workspace(args.out)
    if args.action in ("export", "grade", "practice"):
        order = ALL_PAIRS[args.case]
        if getattr(args, "review", None):
            raise ValueError("This work order requires both physical changes")
        before, view = export(root, order, args.cache)
        if args.action == "practice":
            return practice(root, before, view, sys.stdin)
        if args.action == "export":
            return 0
        result = grade(order, before, args.board, root)
        write(root / "result.json", result)
        print(order.id, result["score"], [k for k, v in result["checks"].items() if not v])
        return int(not result["passed"])
    data = prior if prior else run(root, args)
    if not prior:
        write(root / "summary.json", data)
    from .report import audit, report

    stats = audit(data)
    if args.action == "replay":
        with ProcessPoolExecutor(max_workers=3) as pool:
            jobs = [
                pool.submit(
                    replay_case,
                    root / k,
                    k,
                    view,
                    data["controls"][k],
                    [r for r in data["rows"] if r["case"] == k],
                    args.cache,
                )
                for k, view in data["cases"].items()
            ]
            for job in jobs:
                job.result()
        write(root / "summary.json", data)
    report(root, data, stats)
    return int(not prior and any(r["error"] for r in data["rows"]))
