"""One fresh template readback, one independent simulation per MCU load."""

from pathlib import Path

from ..engineering import review
from ..transferlab.contract import need
from ..transferlab.native import serve
from . import assembly, behavior, orders, physical, simulation


def witnesses(model):
    return [model["witnesses"][name] for name in sorted(model["witnesses"])]


def grade(cfg, root):
    tags = orders.labels(cfg["job"])
    base = assembly.source()
    files = review.files(Path("/delivery"))
    need(
        cfg["mode"] == "controlled"
        and cfg["paths"] == base.paths
        and cfg["source"] == base.source()
        and base.snapshot == review.files(Path("/pristine"))
        and cfg["submitted"] == review.fingerprint(files),
        "binding",
    )
    pcb = physical.inspect(base, files, root / "cad")
    if "issue" in pcb:
        return dict(physical=pcb, status="physical_failure")
    responses = {}
    for tag in tags:
        load, limit = orders.FIXTURES[tag]
        model = behavior.assess(pcb["design"], load, limit)
        requests = witnesses(model)
        sim = simulation.run(requests, root / tag)
        need(simulation.audit(requests, sim), "simulation_evidence")
        responses[tag] = dict(model=model, simulation=sim, status=orders.verdict(model, sim))
    return dict(physical=pcb, responses=responses, status="measured")


if __name__ == "__main__":
    serve(grade)
