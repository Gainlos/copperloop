"""Reconcile saved KiCad assemblies with electrical and measurement evidence."""

from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..marginaudit import runner as audit
from ..netboard import recover
from ..transferlab.contract import need

ARMS = ("sample", "reserve")


def policy(folder):
    return dict(
        parent=audit.LOCK,
        fixture=recover.fixture.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        evidence=digest(Path(__file__).read_bytes()),
    )


def jobs(folder):
    choices = audit.load(folder.parent / "v114")["results"]["lever"]
    catalog = {
        name: list(parts) for family, name, parts in audit.t.s.population() if family == "lever"
    }
    tasks = {}
    for arm in ARMS:
        decision = choices[arm]["decisions"]["lever"]
        name = decision["selected"]
        tasks[name] = dict(arm=arm, parts=catalog[name], mv=decision["actual"])
    need(len(tasks) == 2, "separate choices")
    return tasks


def capture(folder, source, out):
    entries = jobs(folder)
    need(not out.is_symlink() and {p.name for p in out.iterdir()} == set(entries), "deliverables")
    assembly = recover.source(folder.parent, source)
    return {
        name: recover.read(out / name, *assembly, [recover.nodes.TOPOLOGIES[0], job["parts"]])
        for name, job in entries.items()
    }


def verify(folder, receipts):
    entries = jobs(folder)
    need(set(receipts) == set(entries), "cases")
    fitted = recover.nodes.TOPOLOGIES[0]
    outputs = {}
    for name, job in entries.items():
        receipt = receipts[name]
        check = receipt["check"]
        need(check["design"] == job["parts"] and check["topology"] == list(fitted), "parts")
        need(check["pinout"] == recover.pinout(fitted) and not check["changed"], "wiring")
        marks, where = recover.nodes.summarize(job["parts"], fitted)
        need(
            check["margins"] == marks
            and check["points"] == where
            and min(marks) >= 0
            and min(marks[:7]) == job["mv"],
            "electrical",
        )
        outputs[name] = dict(
            **job,
            files=pin(check["files"]),
            native=recover.native(receipt["reports"], check["pinout"]),
        )
    first, second = (receipts[n]["check"] for n in entries)
    need(all(first[k] == second[k] for k in ("mm", "segments", "vias", "pinout")), "fixed layout")
    need(set(first["files"]) == set(second["files"]), "files")
    changes = sorted(k for k in first["files"] if first["files"][k] != second["files"][k])
    need(
        changes == sorted([recover.BOARD, recover.SHEET, "bom.csv", "Sense.kicad_sym"]),
        "change set",
    )
    return dict(
        results=outputs,
        changed=changes,
        mm=first["mm"],
        vias=first["vias"],
        gain_mv=round(outputs[list(entries)[1]]["mv"] - outputs[list(entries)[0]]["mv"], 6),
    )
