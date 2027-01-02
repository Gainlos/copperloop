"""Audit the local search and self-test tradeoff."""

import gzip
import json
import tempfile
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..revision import core
from ..stresstest import runner as prior
from ..transferlab.contract import need
from . import audit, experiment, witness

EXTENSION = "9e361070e71f6cb010bab21aa13291504918e86f8004df37d871d83d32c91b3b"
LOCK = "c30e5f6f10b34b68a80704a20cb32ef3aebe5078d9714fce300450dcd05f77f6"
POLICY = "eb5289579d1e32ae68763dfc143a1ac0c8bd5f070c6fad03ffbe9dcdd9702901"


def code():
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in (witness, audit)}


def load(folder):
    spec = core._read_record(folder / "protocol.json")
    need(pin(spec) == POLICY and spec == experiment.protocol(folder), "protocol")
    doc = core._read_record(folder / "study.json")
    need(
        pin(doc) == LOCK
        and doc["code"] == code()
        and doc["protocol"] == POLICY
        and doc["prior"] == prior.LOCK,
        "study",
    )
    path = folder / "sessions.jsonl.gz"
    need(not path.is_symlink() and path.stat().st_size < 3000000, "size")
    blob = path.read_bytes()
    need(
        digest(blob) == doc["payload"] and doc["batches"] == [digest(gzip.decompress(blob))] * 2,
        "records",
    )
    return doc, blob


def verify(folder, repeat=False):
    meta, buf = load(folder)
    prior.load(folder.parent / "v99")
    actual = audit.summarize(buf, replay=repeat)
    need(pin(actual) == pin(meta["results"]), "audit")
    if repeat:
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "records.gz"
            need(experiment.run(path, True) == meta["batches"][1], "repeat")
    return actual


def inspect(buf, key, budget, arm):
    hit = next((row for row in audit.rows(buf) if row[0][1] == key), None)
    need(hit is not None and budget in audit.cases.BUDGETS and arm in audit.agent.ARMS, "trial")
    case, table = hit
    record = table[str(budget) + "/" + arm]
    need(record == experiment.simulate(case, arm, budget), "execution")
    grade = audit.grade(case, record, arm, budget)
    turns = []
    for levels, point, m in record["events"]:
        values = audit.cases.parts(case[0], levels)
        turns.append(
            dict(parts=values, point=point, margins=m, failed=[i for i, v in enumerate(m) if v < 0])
        )
    return dict(
        case=case,
        answer=record["answer"],
        grade=grade,
        steps=turns,
        labels=audit.cases.study.LABELS[case[0]],
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "testrepair", help="Allocate one local measurement budget to search and self-test"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "summary", "repeat", "inspect", "sensitivity"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "sensitivity":
            p.add_argument("--repeat", action="store_true")
        if action == "inspect":
            p.add_argument("key")
            p.add_argument("budget", type=int, choices=audit.cases.BUDGETS)
            p.add_argument("method", choices=audit.agent.ARMS)


def main(a):
    if a.action in ("check", "repeat"):
        value = verify(a.folder, a.action == "repeat")
    else:
        doc, buf = load(a.folder)
        value = inspect(buf, a.key, a.budget, a.method) if a.action == "inspect" else doc["results"]
    if a.action == "sensitivity":
        from . import border

        value = border.verify(a.folder, buf, EXTENSION, a.repeat)
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
