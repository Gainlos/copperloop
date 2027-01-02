"""Reconcile circuit choices with both electrical and physical evidence."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..coppercost import runner as costs
from ..docking.contract import pin
from ..netboard import recover
from ..netwindow import runner as window
from ..revision import core
from ..stockplan import runner as search
from ..transferlab.contract import need
from . import client, confirm, study

POLICY = "36ceed473afebedeab627c5a20b9b71922f82102f737719f9b9dcbbdb4d5a14b"
LOCK = "c5a97936c0606dc01a1173344570334622af8e1cbb37ee60eba4264a70d9b557"


def code():
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in (study, confirm)}


def load(folder):
    doc = core._read_record(folder / "study.json")
    need(
        pin(doc) == LOCK
        and doc["routing"] == costs.LOCK
        and doc["previous"] == search.LOCK
        and doc["code"] == code(),
        "study",
    )
    protocol = core._read_record(folder / "protocol.json")
    measured = costs.load(folder.parent / "v110")[0]["results"]
    prices = study.costmap(measured)
    need(
        pin(protocol) == POLICY == doc["policy"] and protocol == study.policy(folder, prices),
        "policy",
    )
    proof = window.read(folder / "direct.json.gz", doc["proof"])
    return doc, proof, measured


def check(folder, repeat=False):
    doc, proof, measured = load(folder)
    base = folder.parent
    table = window.load(base / "v104")[1]
    past, profiles, _ = search.load(base / "v109")
    prices = study.costmap(measured)
    stats, values = study.results(table, profiles["directed"], prices)
    need(
        pin(stats) == pin(doc["results"])
        and all(
            stats["stats"][k]["summary"] == past["stats"]["stats"][k]["groups"]["all"]
            for k in ("forecast", "minimal")
        ),
        "totals",
    )
    if repeat:
        need(pin(confirm.direct(values, table, prices, stats["examples"])) == pin(proof), "repeat")
    native = confirm.native(stats, proof, doc["receipts"], measured)
    need(native == doc["observed"], "readback")
    return dict(
        repeated=repeat,
        ran_kicad=False,
        projects=len(doc["receipts"]["projects"]),
        choices=len(native),
        direct_runs=proof["programs"],
        preference_misses=proof["misses"],
        statistics={
            k: dict(mean_mm=v["mean_mm"], mean_vias=v["mean_vias"], below=v["below"])
            for k, v in stats["stats"].items()
        },
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "routeplan", help="Compare target margins, trace changes and via edits"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "repeat", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("index", type=int)
            p.add_argument("method", choices=client.ARMS)
        if name == "compare":
            p.add_argument("source", type=Path)
            p.add_argument("receipts", type=Path)


def main(a):
    if a.action in ("check", "repeat"):
        out = check(a.folder, a.action == "repeat")
    else:
        doc, proof, measured = load(a.folder)
        if a.action == "compare":
            raw = confirm.capture(a.receipts, recover.source(a.folder.parent, a.source))
            observed = confirm.native(doc["results"], proof, raw, measured)
            out = dict(
                matches=pin(raw) == pin(doc["receipts"]) and observed == doc["observed"],
                adopted=False,
            )
        else:
            prices = study.costmap(measured)
            trace = confirm.trace(a.index, a.method, prices)
            key = f"{a.index}/{a.method}"
            answer = trace["answer"]
            out = dict(
                order=a.index, method=a.method, session=trace, native=doc["observed"].get(key)
            )
            if "design" in answer:
                top, d = tuple(answer["topology"]), tuple(answer["design"])
                marks, _ = study.inv.nodes.summarize(d, top)
                model = client.client.model_of(study.inv.spec(a.index))
                out.update(
                    predicted_mv=client.client.project(model, top, d)[0],
                    actual_mv=min(marks[:7]),
                    qualified=min(marks) >= 0,
                    change_mm=prices[top][0],
                    via_edits=prices[top][1],
                )
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
