"""Confirm the exact candidate order, meter prefix, costs and final design."""

import numpy as np

from ..docking.contract import pin
from ..netsearch import instrument, trials
from ..netsearch import inventory as inv
from ..stockaudit import catalog, replay
from ..transferlab.contract import need
from . import client, study


def session(index, method):
    if method in catalog.ARMS:
        return trials.trial(index, method)
    source = instrument.Service(index)
    choice = client.act(source.ask, method)
    events = [
        [x["args"]["topology"], x["args"]["design"], x["args"]["point"], x["reply"]["margins"]]
        for x in source.ledger[1:-1]
    ]
    return dict(answer=choice, events=events, trace=pin(source.ledger))


def confirm(index, method, grades, counts, row, sequence, profiles):
    actual = session(index, method)
    events = actual["events"]
    need(len(events) == row[1], "calls")
    n = 0
    actions = 0
    selected = -1
    edits = -1
    seen = set()
    for k in replay.selection(index, sequence):
        choice = catalog.CHOICES[k]
        length, passed, signature = profiles[k]
        part = events[n : n + length]
        need(
            len(part) > 0 and all((tuple(p), tuple(d)) == choice for p, d, _, _ in part), "sequence"
        )
        need(choice not in seen and all(min(z[3]) >= 0 for z in part[:-1]), "probe")
        seen.add(choice)
        actions += 1
        n += len(part)
        if len(part) == length:
            need(pin(part) == signature, "trace")
            if passed:
                selected = k
                edits = inv.edits(choice[0])
                break
        else:
            need(n == inv.BUDGET and min(part[-1][3]) >= 0, "partial")
        if n == inv.BUDGET:
            break
    if selected == -1:
        status = 2 if counts[-1] else 3
        need(actual["answer"] == dict(review=True), "review")
    else:
        top, d = catalog.CHOICES[selected]
        status = 0 if min(grades[top, d]) >= 0 else 1
        need(actual["answer"] == dict(topology=list(top), design=list(d)), "decision")
    need([selected, n, actions, status, edits] == row.tolist(), "outcome")
    return actual


def examples(tables, grades):
    voltage = np.asarray([min(grades[q][:7]) for q in catalog.CHOICES])
    before = tables["forecast"][:, 0]
    after = tables["minimal"][:, 0]
    good = (tables["forecast"][:, 3] == 0) & (tables["minimal"][:, 3] == 0)
    delta = np.where(good, voltage[after] - voltage[before], np.inf)
    low = np.where(good, voltage[after], np.inf)
    return list(
        dict.fromkeys(
            [3147, 3265, 15685, 1022, 140406, 106741, int(delta.argmin()), int(low.argmin())]
        )
    )


def summary(table, profiles, tables, previous):
    grades = inv.lookup(table)
    counts = inv.feasible(table)
    special = examples(tables, grades)
    edge = {i for record in previous["cases"].values() for ids in record.values() for i in ids}
    extra = {
        i for record in replay.exceptions(tables).values() for ids in record.values() for i in ids
    }
    indices = sorted(set(inv.selected()) | set(replay.additional()) | edge | extra | set(special))
    digests = {}
    recorded = {str(k): {} for k in special}
    for method in study.ALL:
        seq = study.sequence(method)
        data = profiles["directed" if method in study.SCORES else method]
        for index in indices:
            actual = confirm(index, method, grades, counts[index], tables[method][index], seq, data)
            digests[f"{index}/{method}"] = pin(actual)
            if index in special:
                recorded[str(index)][method] = actual
    return dict(
        orders=len(indices),
        trials=len(digests),
        replay=pin(digests),
        examples=recorded,
        keys=special,
    )


def example(i, grades, sessions=None):
    runs = {}
    for method in study.ALL:
        data = session(i, method) if sessions is None else sessions[method]
        final = None
        status = "unresolved"
        if "design" in data["answer"]:
            q = data["answer"]
            top, design = tuple(q["topology"]), tuple(q["design"])
            marks, _ = inv.nodes.summarize(design, top)
            need(marks == grades[top, design], "marks")
            final = dict(**q, margins=marks)
            status = "escape" if min(marks) < 0 else "pass"
        runs[method] = dict(status=status, events=data["events"], final=final)
    counts = inv.brute(i, grades)
    if not counts[-1]:
        for r in runs.values():
            if r["status"] == "unresolved":
                r["status"] = "infeasible"
    return dict(index=i, stock=inv.decode(i), solutions=counts, arms=runs)


def display(table, stats, proof):
    grades = inv.lookup(table)
    data = [example(i, grades, proof["examples"][str(i)]) for i in proof["keys"]]
    return dict(summary={k: stats["stats"][k]["groups"]["all"] for k in study.ALL}, examples=data)
