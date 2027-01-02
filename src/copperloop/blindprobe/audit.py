"""Tie every accepted measurement to a separately checked KiCad file set."""

import gzip
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..servicebench import evidence, policy, referee, revision, runner
from ..serviceplan import audit as receipts
from ..transferlab.contract import need
from . import hub, instrument, transfer

POLICY = "bf428f806539899bf02ffee694a2c729e2b7f53a8f35748baade553aa9dc53fd"
CLIENT = "c830201701976df5fc3811d6242153ad0ac3d38807d326954b860ea97f040ecb"
LOCK = "8db79dd1a0b0cb3279144a4cf673325f671ae4b3b54118f771730fb1785ae7bc"


def protocol(folder):
    spec = core._read_record(folder / "protocol.json")
    need(
        pin(spec) == POLICY
        and spec["plan"] == digest((folder / "PLAN.md").read_bytes())
        and spec["source"] == runner.LOCK,
        "protocol",
    )
    need(
        pin(spec["client"]) == pin(transfer.identity()) == CLIENT
        and spec["adapter"] == digest(Path(hub.__file__).read_bytes()),
        "program",
    )
    return spec


def assemble(source, receipts, folder):
    need(".." not in folder.parts, "path")
    for index, entry in receipts.items():
        decision = entry["decision"]["parts"]
        files = revision.replace(source, decision)
        need(core._index(files) == entry["index"] and pin(entry["index"]) == index, "artifacts")
        core._write_snapshot(folder / index, files)
        saved = core._read_snapshot(folder / index, entry["index"])
        need(pin(evidence.examine(saved, source)) == pin(decision), "identity")


def inspect(grade, session, record, proofs):
    grade["feasible"] = record["budget"] is not None
    for t in session["ledger"]:
        if t["name"] not in ("probe", "open_order"):
            continue
        levels = t["reply"]["start"] if t["name"] == "open_order" else t["args"]["levels"]
        independent = referee.scalar(record["settings"], policy.apply(hub.parts(levels)))
        need(
            all(
                abs(a - b) <= 1.01e-6 and (a < 0) == (b < 0)
                for a, b in zip(independent, t["reply"]["reserves"], strict=True)
            ),
            "reserves",
        )
    if grade["status"] != "selected":
        return
    choice = dict(parts=hub.parts(session["decision"]["levels"]))
    rating = referee.grade(record, choice)
    need(
        not rating["failures"] and grade["feasible"] and rating["parts"] == grade["edits"],
        "false release",
    )
    grade["minimal"] = rating["ok"]
    grade["parts"] = choice["parts"]
    (index,) = [k for k, v in proofs.items() if pin(v["decision"]) == pin(choice)]
    grade["project"] = index


def summary(values):
    table = {}
    for arm in instrument.ARMS:
        rows = [values[k + "-" + arm] for k in policy.SELECTED]
        possible = [g for g in rows if g["feasible"]]
        table[arm] = dict(
            feasible=len(possible),
            accepted=sum(g["status"] == "selected" for g in possible),
            minimal=sum(g.get("minimal", False) for g in possible),
            unresolved=sum(g["status"] == "deferred" for g in possible),
            impossible=len(rows) - len(possible),
            released_impossible=sum(g["status"] == "selected" and not g["feasible"] for g in rows),
            probes=sum(g["probes"] for g in rows),
            at_cap=sum(g["cap"] for g in rows),
            budget_exhausted=sum(g["cap"] and g["status"] == "deferred" for g in rows),
            runtime=sum(g["status"] == "runtime" for g in rows),
            timeout=sum(g["status"] == "timeout" for g in rows),
        )
    return table


def validate(folder, batches, proofs):
    spec = protocol(folder)
    reference, prior = runner.load(folder.parent / "v85")
    for idx, entry in proofs.items():
        need(
            idx == pin(entry["index"]) and pin(entry["native"]) == pin(prior["submitted"]), "native"
        )
    grades, different = transfer.paired(spec, batches, hub.meter)
    for values, batch in zip(grades, batches, strict=True):
        for k, g in values.items():
            inspect(g, batch["sessions"][k], reference["tasks"][k.split("-")[0]], proofs)
    used = {g["project"] for values in grades for g in values.values() if "project" in g}
    return (
        dict(
            arms=summary(grades[0]),
            reverse=summary(grades[1]),
            different=different,
            projects=len(used),
        ),
        grades,
        {k: proofs[k] for k in used},
    )


def load(folder):
    meta = core._read_record(folder / "study.json")
    payload = folder / "sessions.json.gz"
    need(
        pin(meta) == LOCK
        and meta["receipts"] == receipts.LOCK
        and not payload.is_symlink()
        and payload.stat().st_size < 2_000_000,
        "archive",
    )
    blob = payload.read_bytes()
    need(digest(blob) == meta["payload"], "payload")
    record = parse(gzip.decompress(blob))
    summary, grades, used = validate(folder, record["batches"], record["native"])
    need(
        pin(used) == pin(record["native"])
        and pin(summary) == pin(meta["summary"])
        and pin(grades) == meta["scores"],
        "results",
    )
    return summary, grades, record
