"""Direct program checks, preference misses and file-backed cost reconciliation."""

import numpy as np

from ..coppercost import geometry
from ..docking.contract import pin
from ..netboard import recover
from ..netsearch import instrument
from ..netsearch import inventory as inv
from ..revision import core
from ..stockaudit import catalog, compute, replay
from ..transferlab.contract import need
from . import client


def trace(index, arm, prices):
    meter = instrument.Service(index)
    spec = meter.ask("order", {})

    def measure(top, d, point):
        return meter.ask("measure", dict(topology=list(top), design=list(d), point=list(point)))[
            "margins"
        ]

    decision = client.execute(spec, arm, prices, measure)
    meter.ask("review" if "review" in decision else "submit", decision)
    return dict(answer=decision, history=meter.ledger)


def missed(rows, table):
    grades = inv.lookup(table)
    possible = np.zeros(inv.SIZE, dtype=bool)
    reserve = np.array([min(grades[q][:7]) for q in catalog.CHOICES])
    for j, (top, d) in enumerate(catalog.CHOICES):
        if reserve[j] >= client.PREFERENCE and min(grades[top, d]) >= 0:
            possible[compute.blocks()[d]] = True
    choice = rows["headroom"][:, 0]
    ids = np.flatnonzero(possible & ((choice < 0) | (reserve[choice] < client.PREFERENCE)))
    return list(map(int, ids))


def direct(rows, table, prices, examples):
    misses = missed(rows, table)
    keys = sorted(set([*inv.selected(), *replay.additional(), *examples, *misses]))
    grades = inv.lookup(table)
    traces = {}
    keep = {}
    for i in keys:
        counts = inv.brute(i, grades)
        for arm in client.ARMS:
            rec = trace(i, arm, prices)
            answer = rec["answer"]
            measurements = rec["history"][1:-1]
            selected = -1
            changes = -1
            if "design" in answer:
                top, d = instrument.parse(inv.spec(i), answer)
                selected = catalog.BY_CHOICE[top, d]
                changes = inv.edits(top)
                status = int(min(grades[top, d]) < 0)
            else:
                status = 2 if counts[-1] else 3
            tried = sum(not any(q["args"]["point"]) for q in measurements)
            need(
                [selected, len(measurements), tried, status, changes] == rows[arm][i].tolist(),
                "decision",
            )
            k = f"{i}/{arm}"
            traces[k] = pin(rec)
            if i in examples or i in misses:
                keep[k] = rec
    return dict(
        orders=len(keys), programs=len(traces), misses=misses, digest=pin(traces), recorded=keep
    )


def capture(root, assembly):
    links = core._read_record(root / "links.json")
    keys = set(links.values()) - {None}
    need(
        not root.is_symlink() and {f.name for f in root.iterdir()} == {"links.json", *keys}, "scope"
    )
    data = {}
    for key in sorted(keys):
        dest = root / key
        need(
            not dest.is_symlink()
            and {p.name for p in dest.iterdir()} == {"project", "native.json"},
            "directory",
        )
        record = core._read_record(dest / "native.json")
        files = core._read_snapshot(dest / "project", record["check"]["files"])
        obs = recover.inspect(files, *assembly)
        need(pin(obs["files"]) == key and pin(obs) == pin(record["check"]), "delivery")
        data[key] = dict(**record, geometry=pin(geometry.parse(files[recover.BOARD])))
    return dict(links=links, projects=data)


def native(results, proof, receipt, measurements):
    items = receipt["projects"]
    links = receipt["links"]
    need(
        set(links.values()) - {None} == set(items)
        and set(links) == {f"{idx}/{arm}" for idx in results["examples"] for arm in client.ARMS},
        "receipts",
    )
    ledger = {tuple(row["topology"]): row for row in measurements["changes"]}
    reports = {}
    for k, target in links.items():
        answer = proof["recorded"][k]["answer"]
        if target is None:
            need(answer == dict(review=True), "missing")
            continue
        row = items[target]
        facts = row["check"]
        top = tuple(facts["topology"])
        need(pin(facts["files"]) == target and row["geometry"] == ledger[top]["geometry"], "route")
        recover.native(row["reports"], recover.pinout(top))
        need(
            facts["pinout"] == recover.pinout(top)
            and facts["changed"] == recover.changed_nets(top),
            "terminals",
        )
        need(answer == dict(design=facts["design"], topology=list(top)), "parts")
        marks, points = inv.nodes.summarize(answer["design"], top)
        need(facts["margins"] == marks and facts["points"] == points, "circuit")
        reports[k] = dict(
            qualified=min(marks) >= 0,
            minimum=min(marks[:7]),
            mm=ledger[top]["mm"],
            vias=ledger[top]["vias"],
        )
    return reports
