"""Independent receipt for controlled, recipe-free KiCad projects."""

import csv
from pathlib import Path

from ..engineering import review
from ..filterbench.project import Project
from ..intake import screen
from ..transferlab import native, preservation, readback
from ..transferlab.contract import need
from . import artifacts, guard

BILL = "monitor-bom.csv"


def inspect(job, base, files, root):
    """All submissions in this audit come from the pinned stress corpus."""
    scope = guard.inspect(base.snapshot, files, base.paths, job)
    if not all(scope["checks"][k] for k in ("files", "immutable", "libraries", "library_tables")):
        return dict(scope=scope, status="unresolved" if scope["unresolved"] else "scope_failure")
    before, original, old = readback.native(base, base.snapshot, root / "original")
    need(not screen.blockers(before), "unclean_source")
    initial = readback.read_parts(original)
    terminals = readback.terminals(original)
    readback.branch(job, terminals, initial)
    after, xml, pcb = readback.native(base, files, root / "candidate")
    protected = preservation.compare(old, pcb)
    inventory = readback.read_parts(xml)
    actual = readback.terminals(xml)
    changed = sorted(k for k in initial if inventory.get(k) != initial[k])
    checks = dict(
        scope=scope["passed"],
        native=not screen.blockers(after),
        diagnostics=after["diagnostics"] == before["diagnostics"],
        preserved=protected["passed"],
        legacy=not changed,
    )
    evidence = dict(
        scope=scope,
        before=before,
        after=after,
        preservation=protected,
        changed=changed,
        checks=checks,
    )
    try:
        orders, pins, values = artifacts.components(job, inventory)
        checks["inventory"] = (
            set(inventory) == initial.keys() | orders.keys() and not initial.keys() & orders.keys()
        )
        checks["netlist"] = actual == (terminals | pins)
        checks["population"] = artifacts.procurement(files[BILL]) == orders
        evidence.update(channels=values, expected_order=orders)
        layout = artifacts.positions(pcb, orders, inventory, pins)
        checks["mounts"] = True
        evidence["geometry"] = artifacts.routes(job, old, pcb, layout)
        checks["copper"] = True
    except (ValueError, KeyError, TypeError, IndexError, csv.Error) as exc:
        return dict(
            evidence,
            status="unresolved",
            issue=str(exc)
            if isinstance(exc, ValueError) and str(exc).isidentifier()
            else "unsupported_input",
        )
    if scope["unresolved"]:
        return dict(evidence, status="unresolved", issue="scope_unclear")
    if not all(checks.values()):
        return dict(evidence, status="physical_failure")
    result = native.simulate({}, job, evidence, "grade", root)
    return dict(evidence, **result)


def grade(cfg, root):
    base = Project(cfg["paths"], review.files(Path("/pristine")), {})
    files = review.files(Path("/delivery"))
    need(
        cfg["mode"] == "controlled"
        and base.source() == cfg["source"]
        and review.fingerprint(files) == cfg["submitted"]
        and "channels.json" not in files,
        "input_identity",
    )
    return inspect(cfg["job"], base, files, root)


if __name__ == "__main__":
    native.serve(grade)
