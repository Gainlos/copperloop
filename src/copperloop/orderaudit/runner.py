"""Replay the order and budget sensitivity of the fixed and reuse clients."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..testrepair import runner as prior
from ..transferlab.contract import need
from . import compute, direct
from . import model as m

LOCK = "db303c6dcb5e88dc7e4592c49a0111b8a83a29d9f5b3215d824afae6a1357039"


def protocol(folder):
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={
            k.__name__: digest(Path(k.__file__).read_bytes())
            for k in (m, compute, direct, m.witness)
        },
        client=pin(prior.experiment.protocol(folder.parent / "v101")),
        previous=prior.LOCK,
        points=pin(m.POINTS),
        budgets=list(m.BUDGETS),
        checks=list(m.CHECKS),
        arms=list(m.ARMS),
        orders=pin(m.ORDERS),
    )


def restore(rows, cases):
    # JSON arrays lose the type used to distinguish a stock assembly from a modified one.
    need(len(rows) == len(cases), "count")
    for row, case in zip(rows, cases, strict=True):
        need(pin(row["case"]) == pin(case), "case")
        row["case"] = case
    return rows


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["protocol"] == protocol(folder)
        and meta["protocol"]["client"] == prior.POLICY,
        "study",
    )
    path = folder / "paths.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 1000000, "path")
    raw = path.read_bytes()
    need(digest(raw) == meta["payload"], "archive")
    return meta, restore(parse(gzip.decompress(raw)), m.cases.benchmark())


def check(folder, repeat=False):
    meta, paths = load(folder)
    if repeat:
        fresh = [m.path(row["case"]) for row in paths]
        need(pin(fresh) == pin(paths), "candidate paths")
        paths = fresh
    summary, tensors = compute.summarize(paths)
    need(pin(summary) == pin(meta["summary"]), "counts")
    if repeat:
        proof = direct.verify(paths, tensors)
        need(pin(proof) == pin(meta["crosscheck"]), "direct")
    return dict(
        orders=len(m.ORDERS),
        cases=len(paths),
        original_runs=meta["crosscheck"]["count"],
        reran_program=repeat,
        summary={
            g: {
                b: dict(
                    mean=r["delta"]["mean"],
                    improved=r["improved"],
                    worse=r["worse"],
                    missed=r["errors_after"]["max"],
                )
                for b, r in v["results"].items()
            }
            for g, v in summary.items()
        },
    )


def inspect(paths, key, budget, index):
    need(type(index) is int and 0 <= index < len(m.ORDERS) and budget in m.BUDGETS, "range")
    match = [x for x in paths if x["case"][1] == key]
    need(len(match) == 1, "case")
    row = match[0]
    order = m.ORDERS[index]
    results = {}
    for arm in m.ARMS:
        events, answer = m.project(row, order, arm == "reuse8", budget)
        results[arm] = dict(
            count=len(events),
            status=row["status"] if "levels" in answer else "review",
            choice=answer,
            measurements=events,
        )
    return dict(
        key=key,
        cohort=m.cases.cohort(row["case"]),
        order=order,
        index=index,
        budget=budget,
        results=results,
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "orderaudit", help="Replay the effect of test order on measured repairs"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "repeat", "inspect"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("key")
            p.add_argument("--budget", type=int, choices=m.BUDGETS, default=28)
            p.add_argument("--order", type=int, default=0)


def main(a):
    if a.action == "inspect":
        out = inspect(load(a.folder)[1], a.key, a.budget, a.order)
    else:
        out = check(a.folder, a.action == "repeat")
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
