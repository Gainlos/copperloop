"""Measure a physical panel once, independently of any decoder or order."""

from itertools import combinations
from pathlib import Path

from ..engineering import review
from ..transferlab.contract import need
from ..transferlab.native import serve
from . import build, physical, spice


def all_inputs():
    return [keys for n in range(4) for keys in combinations(range(9), n)]


def batches():
    states = all_inputs()
    return [states[i : i + 53] for i in range(0, len(states), 53)]


def grade(cfg, root):
    base = build.base()
    data = review.files(Path("/delivery"))
    need(
        cfg["mode"] == "controlled"
        and cfg["job"] == "keyboard"
        and cfg["paths"] == base.paths
        and cfg["source"] == base.source()
        and review.files(Path("/pristine")) == base.snapshot
        and review.fingerprint(data) == cfg["submitted"],
        "input_identity",
    )
    rec = physical.inspect(data, root / "cad")
    if "issue" in rec:
        return dict(status="physical_failure", physical=rec)
    results = [spice.measure(rec["slots"], rec["diodes"], actions) for actions in batches()]
    if not all(row["converged"] for row in results):
        return dict(
            status="unresolved", issue="step_convergence", physical=rec, measurements=results
        )
    return dict(status="measured", physical=rec, measurements=results)


if __name__ == "__main__":
    serve(grade)
