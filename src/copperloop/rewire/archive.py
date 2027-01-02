"""Record rejected alternatives too, including an insufficient one-wire repair."""

from dataclasses import asdict
from pathlib import Path

from ..blind.workorder import digest
from ..docking import contract
from ..revision import core
from ..sheetdc import native
from ..sheetfem import audit as fem
from ..transferlab.contract import need
from . import grade, order, permit, witness

LOCK = "e78c03eec975c5c20b849efc7bb94f2ee365d388f7dca88042065e600fb9c980"


def policy(folder):
    fem.load(folder.parent / "v77")
    return dict(
        previous=fem.STAMP,
        plan=digest((folder / "PLAN.md").read_bytes()),
        sources={
            x: digest(Path(__file__).with_name(x + ".py").read_bytes())
            for x in ("grade", "permit", "witness", "order")
        },
        orders={k: asdict(v) for k, v in order.ORDERS.items()},
    )


def reference(base, item, key):
    original = order.start(base, item)
    change = permit.build(original, item, *witness.intervention(key))
    return original, change


def collect(folder, project, dest, *, export=False):
    need(".." not in dest.parts, "path")
    core._fresh(dest, (folder.parent, project))
    base = native.files(folder.parent / "v72", project)
    dest.mkdir(parents=True)
    core._write_record(dest / "policy.json", policy(folder))
    lab = grade.Instrument()
    rows = []
    for key, item in order.ORDERS.items():
        start, alt = reference(base, item, key)
        before = lab.accept(start, item, start)
        result = lab.accept(start, item, alt)
        grade.delta_proof(before, result, lab.projects)
        entry = dict(key=key, start=before, after=result)
        rows.append(entry)
        core._write_record(dest / (key + ".json"), entry)
        if export:
            for name, data in (("start", start), ("alternative", alt)):
                target = dest / key / name
                target.mkdir(parents=True)
                for f, content in data.items():
                    (target / f).write_bytes(content)
    data = dict(entries=rows, **lab.snapshot())
    core._write_record(dest / "data.json", data)
    return core._read_record(dest / "data.json")


def report(data):
    projects = data["projects"]
    cache = data["solutions"]
    need(len(data["entries"]) == len(order.ORDERS), "matrix")
    seen = set()
    links = set()
    for p in projects.values():
        grade.model(p, cache)
        links.update(x for t in p["observations"] for x in t["keys"].values())
    need(links == cache.keys(), "orphan_solve")
    table = {}
    for entry, key in zip(data["entries"], order.ORDERS, strict=True):
        need(entry["key"] == key, "order")
        item = order.ORDERS[key]
        start, after = entry["start"], entry["after"]
        for candidate in (start, after):
            ref = candidate["sha"]
            seen.add(ref)
            need(
                contract.pin(grade.budget(item, projects[ref]))
                == contract.pin(candidate["measurement"]),
                "budget",
            )
        need(start["delta"] == dict(action="keep", side=None, bends=0, nm=0, path=[]), "start")
        grade.delta_proof(start, after, projects)
        side, path = witness.intervention(key)
        need(after["delta"]["side"] == side and after["delta"]["path"] == path, "witness")
        a, b = start["measurement"], after["measurement"]
        if a["ok"]:
            choice = "keep"
        elif a["review"]:
            need(not b["ok"], "refuted_review")
            choice = "review"
        else:
            need(b["ok"], "unresolved")
            choice = side
        table[key] = dict(
            action=choice,
            allowance=order.limits(item, 250)["copper_na"],
            before=a["limits"]["250"]["used_na"],
            after=b["limits"]["250"]["used_na"],
            side=side,
            length_nm=after["delta"]["nm"],
            lower_na=a["proof_na"],
        )
    need(seen == projects.keys(), "orphan_project")
    for i, j in ((2, 3), (4, 5)):
        before, after = data["entries"][i : j + 1]
        need(
            all(before[stage]["sha"] == after[stage]["sha"] for stage in ("start", "after")),
            "mismatch",
        )
    return dict(orders=table, projects=len(seen), network_solves=len(cache))


def load(folder):
    data = core._read_record(folder / "proof.json")
    need(
        contract.pin(data) == LOCK and contract.pin(policy(folder)) == contract.pin(data["policy"]),
        "proof",
    )
    need(contract.pin(report(data["data"])) == contract.pin(data["summary"]), "assessment")
    return data
