"""Independent enumeration of small undirected labelled passive multigraphs."""

from collections import Counter
from itertools import combinations, combinations_with_replacement, islice, product

import numpy as np

from ..design import network
from ..design.contract import NETS, VALUES, procurement
from .brief import STRESS

GATES = ("prior", "early", "combined", "near_short")


def graphs(count):
    # "OUT", "VIN" and "GND" are distinguished ports. A and B are interchangeable.
    # Generate every type/end-point multiset before checking any electrical score.
    if type(count) is not int or not 1 <= count <= 3:
        raise ValueError("Expected one to three parts")
    edges = [(kind, a, b) for kind in VALUES for a, b in combinations(NETS, 2)]
    seen = set()
    for rows in combinations_with_replacement(edges, count):
        nets = {f"{k}{i}": [a, b] for i, (k, a, b) in enumerate(rows, 1)}
        template = network.electrical(STRESS, nets, {r: VALUES[r[0]][0] for r in nets})
        if network.problems(template):
            continue
        key = network.graph_key(template)
        if key in seen:
            continue
        seen.add(key)
        yield template, rows


def assignments(task, rows):
    repeated = [i for i in range(1, len(rows)) if rows[i] == rows[i - 1]]
    for values in product(*(VALUES[r[0]] for r in rows)):
        if any(values[i] < values[i - 1] for i in repeated):
            continue
        # Preserve generation order explicitly. The analysis task sorts its references.
        assigned = {
            f"{row[0]}{i}": value
            for i, (row, value) in enumerate(zip(rows, values, strict=True), 1)
        }
        if assigned.keys() != task.initial.keys() or any(
            v not in VALUES[k[0]] for k, v in assigned.items()
        ):
            raise ValueError("Catalogue assignment changed component family")
        yield assigned


def gate(scene, check):
    if scene in ("combined", "near_short"):
        return scene
    return "early" if scene == "sag" and check.us == 20 else "prior"


def _batch(task, offers):
    weakest = {k: np.full(len(offers), np.inf) for k in GATES}
    nominal = np.full(len(offers), np.inf)
    for scene, check, values in network.predict(task, offers):
        key = gate(scene, check)
        margins = np.minimum(values - check.low, check.high - values) / (check.high - check.low)
        weakest[key] = np.minimum(weakest[key], margins.min(axis=1))
        nominal = np.minimum(nominal, margins[:, 0])
    all_scores = np.stack(list(weakest.values()))
    score = all_scores.min(axis=0)
    accepted = score >= 0
    old = weakest["prior"] >= 0
    totals = dict(nominal=int((nominal >= 0).sum()), all=int(accepted.sum()), prior=int(old.sum()))
    for key in GATES[1:]:
        without = np.minimum.reduce([v for k, v in weakest.items() if k != key])
        totals["minus_" + key] = int((without >= 0).sum())
        totals["only_" + key] = int((old & (weakest[key] >= 0)).sum())
    return totals, score


def census(count):
    totals = Counter()
    records = []
    best = None
    for task, rows in graphs(count):
        key = network.graph_key(task)
        offers = iter(assignments(task, rows))
        counts = Counter()
        nearest = None
        while batch := list(islice(offers, 512)):
            filtered = []
            for b in batch:
                order = procurement(b)
                if order["within_budget"] and not order["shortage"]:
                    filtered.append(b)
            counts["catalogue"] += len(batch)
            counts["eligible"] += len(filtered)
            if not filtered:
                continue
            passes, scores = _batch(task, filtered)
            counts.update(passes)
            i = int(np.argmax(scores.round(10)))
            score = round(float(scores[i]), 10)
            candidate = dict(
                margin=score, netlist={p.ref: [p.a, p.b] for p in task.parts}, bom=filtered[i]
            )
            if nearest is None or score > nearest["margin"]:
                nearest = candidate
            if best is None or score > best["margin"]:
                best = candidate
        totals.update(counts)
        records.append(dict(graph=key, counts=dict(counts), best=nearest))
    return dict(parts=count, graphs=len(records), counts=dict(totals), best=best, records=records)
