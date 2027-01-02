"""Read-only, independent, unprivileged grading process for compiled development copies."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind.workorder import canonical, parse
from ..engineering import review
from ..filterbench.project import Project
from . import complete, electrical, readback, spice
from .contract import need


def verdict(analytical, check):
    if check["status"] != "confirmed" or analytical["status"] == "unresolved":
        return "unresolved"
    return {"failed": "electrical_failure", "passed": "pass"}[analytical["status"]]


def grade(cfg, root):
    base = Project(cfg["paths"], review.files(Path("/pristine")), {})
    files = review.files(Path("/delivery"))
    need(
        cfg["submitted"] == review.fingerprint(files) and cfg["source"] == base.source(),
        "input_identity",
    )
    job = cfg["job"]
    receipt = complete.verify(base, job, files)
    pcb = readback.inspect(job, base, files, root)
    result = dict(receipt=receipt, physical=pcb)
    if not all(pcb["checks"].values()):
        return dict(result, status="physical_failure")
    return simulate(result, job, pcb, cfg["mode"], root)


def simulate(result, job, pcb, mode, root):
    analysis = electrical.evaluate(job.split("-")[1], pcb["channels"])
    need(electrical.audit(analysis), "electrical_replay")
    if mode == "outage":
        os.environ["PATH"] = "/no-engine"
    if not analysis["extrema"]:
        return dict(result, analysis=analysis, status="unresolved", issue="no_extrema")
    cases = electrical.spice_cases(analysis)
    validation = spice.run(cases, root / "spice")
    need(spice.audit(cases, validation), "spice_replay")
    return dict(result, analysis=analysis, spice=validation, status=verdict(analysis, validation))


def serve(grader):
    cfg = parse(sys.stdin.buffer.read(16384))
    with TemporaryDirectory() as tmp:
        try:
            outcome = grader(cfg, Path(tmp))
        except (
            OSError,
            RuntimeError,
            ValueError,
            ArithmeticError,
            KeyError,
            TypeError,
            IndexError,
        ) as exc:
            reason = str(exc)
            outcome = dict(
                status="unresolved",
                issue=reason if len(reason) <= 60 and reason.isidentifier() else type(exc).__name__,
            )
    print(canonical(outcome).decode("ascii"), end="")


if __name__ == "__main__":
    serve(grade)
