"""Inspect a stock order with an optional preference, then verify it independently."""

import json
from itertools import product
from pathlib import Path

from ..docking.contract import pin
from ..revision import core
from ..routeplan import runner as prior
from ..transferlab.contract import need
from . import evaluate as e
from . import planner as p

POLICY = "d1761aa7e65653cb5ce7b196c49bf4fe1242b2f2fed76d8bd232fda671b254cd"
LOCK = "a8d909cf7e7f874578fcf983488808641caa33582738674563dc3fb3655ca2b8"


def load(folder):
    doc = core._read_record(folder / "study.json")
    need(pin(doc) == LOCK and doc["previous"] == prior.LOCK, "study")
    protocol = core._read_record(folder / "protocol.json")
    need(pin(protocol) == POLICY == doc["policy"] and protocol == e.policy(folder), "policy")
    previous, _, geometry = prior.load(folder.parent / "v111")
    return doc, previous["results"], prior.study.costmap(geometry)


def check(folder, repeat=False):
    doc, previous, prices = load(folder)
    base = folder.parent
    table = prior.window.load(base / "v104")[1]
    profiles = prior.search.load(base / "v109")[1]["directed"]
    results = e.study(table, prices, profiles, previous)
    need(pin(results) == pin(doc["results"]), "totals")
    if repeat:
        need(e.verify(table, prices, profiles) == doc["proof"], "replay")
    return dict(repeated=repeat, proof=doc["proof"], results=results)


def inspect(folder, index, target, mode):
    p.validate(target, mode)
    spec = e.inv.spec(index)
    prices = load(folder)[2]
    trace = e.trial(index, mode, target, prices)
    answer = trace["answer"]
    # Only inspect the complete endpoint table after committing the decision.
    grades = e.inv.lookup(prior.window.load(folder.parent / "v104")[1])
    candidates = product(product(*spec["ports"]), product(*spec["stock"]))
    valid = [q for q in candidates if min(grades[q]) >= 0]
    best = max((min(grades[q][:7]) for q in valid), default=None)
    result = dict(
        index=index,
        mode=mode,
        preference_mv=target,
        stock=spec["stock"],
        budget=spec["budget"],
        calls=len(trace["events"]),
        session=trace,
        audit_best_mv=best,
        audit_feasible=len(valid),
        studied=target in p.TARGETS,
    )
    if "design" in answer:
        top, d = tuple(answer["topology"]), tuple(answer["design"])
        marks = grades[top, d]
        mv = min(marks[:7])
        result.update(
            qualified=min(marks) >= 0,
            actual_mv=mv,
            predicted_mv=p.prediction(p.client.model_of(spec), top, d, mode),
            change_mm=prices[top][0],
            via_edits=prices[top][1],
        )
        if min(marks) < 0:
            reason = "electrical_failure"
        elif mv >= target:
            reason = "attained"
        elif best is not None and best >= target:
            reason = "missed_preference"
        else:
            reason = "unreachable_preference"
    else:
        reason = "unresolved" if valid else "infeasible"
    return dict(**result, reason=reason)


def arguments(cmd):
    sub = cmd.add_parser(
        "reserveplan", help="Compare requested voltage margins with independently verified designs"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "repeat", "inspect"):
        arg = sub.add_parser(action)
        arg.add_argument("folder", type=Path)
        if action == "inspect":
            arg.add_argument("index", type=int)
            arg.add_argument("target", type=float, help="Soft voltage margin in mV")
            arg.add_argument("mode", choices=p.MODES)


def main(a):
    if a.action == "inspect":
        result = inspect(a.folder, a.index, a.target, a.mode)
    else:
        result = check(a.folder, a.action == "repeat")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
