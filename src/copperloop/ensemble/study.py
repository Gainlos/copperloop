"""Commit each choice before starting native verification. Exact clones share measurements."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..chord import archive as single
from ..chord import assembly, decoder
from ..chord.study import execute, pin
from ..engineering.review import fingerprint
from ..revision import core
from ..transferlab.contract import need
from . import orders as o
from . import planner, solver


def policy(folder):
    root = Path(__file__).parent
    names = ("orders", "solver", "estimate", "planner", "study", "../chord/audit")
    base = single.pinned(folder.parent / "v69")
    return dict(
        version="multi-1",
        single=single.POLICY,
        image=base["image"],
        plan=digest((folder / "PLAN.md").read_bytes()),
        groups=o.GROUPS,
        arms=list(o.ARMS),
        limit=o.SEARCH,
        via=o.VIA,
        modules={k: digest((root / (k + ".py")).read_bytes()) for k in names},
    )


def material(plan, cache):
    ref = plan["attempts"][plan["winner"]]
    design = cache[pin([ref["slots"], ref["diodes"]])]
    return assembly.emit(design["slots"], design["diodes"], design["wires"])


def prepare():
    orders = {}
    cache = {}
    boards = {}
    proofs = {}
    for name in o.GROUPS:
        groups = o.pairs(name)
        stages = {}
        minimum = solver.solve(groups)
        if minimum["minimum"] is None:
            proofs[name] = parse(canonical(list(solver.iter_obstructions(groups))))
        for arm in o.ARMS:
            plan, chosen = planner.propose(groups, arm, cache)
            if chosen:
                _, table = chosen
                project = material(plan, cache)
                board = fingerprint(project)
                need(boards.setdefault(board, project) == project, "project_identity")
                plan.update(
                    board=board,
                    submission=fingerprint({**project, decoder.FILE: decoder.emit(table)}),
                )
            stages[arm] = plan
        orders[name] = dict(exact=minimum, trials=stages)
    return (
        dict(orders=orders, routes=cache, proofs={k: pin(v) for k, v in proofs.items()}),
        boards,
        proofs,
    )


def run(folder, out):
    config = policy(folder)
    need(config == core._read_record(folder / "protocol.json"), "ensemble_policy")
    core._fresh(out, (folder.parent,))
    out.mkdir(parents=True)
    core._write_record(out / "protocol.json", config)
    setup, boards, proofs = prepare()
    core._write_record(out / "setup.json", setup)
    core._write_record(out / "proofs.json", proofs)
    print(
        len(boards),
        "panels",
        len(setup["routes"]),
        "route attempts after deduplication",
        flush=True,
    )

    def measure(key):
        record = execute(boards[key], config["image"])
        core._write_record(out / (key + ".json"), record)
        print(
            key[:12],
            record["status"],
            record.get("issue") or record.get("physical", {}).get("issue"),
            flush=True,
        )
        return key, record

    with ThreadPoolExecutor(3) as pool:
        records = dict(pool.map(measure, boards))
    need(policy(folder) == config, "program_change")
    result = dict(policy=pin(config), setup=pin(setup), records=records)
    core._write_record(out / "measurements.json", result)
    return result
