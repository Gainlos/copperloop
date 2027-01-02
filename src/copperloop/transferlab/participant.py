"""One attempt, with fixed mechanical and component budgets. No final grader feedback."""

from . import placement, selector
from .contract import JOBS, need, validate


def solve(job, pcb, pairs=289, steps=131072):
    need(job in JOBS, "unknown_job")
    choice = selector.choose(job.split("-")[1], pairs)
    geometry = placement.solve(pcb, list(JOBS[job]), steps)
    result = dict(selection=choice["stats"], placement=geometry["stats"], channels=None)
    if choice["channels"] and geometry["channels"]:
        values = [
            dict(pos, **selected)
            for pos, selected in zip(geometry["channels"], choice["channels"], strict=True)
        ]
        validate(job, values)
        result["channels"] = values
    return result
