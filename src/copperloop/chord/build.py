"""Participants can vary geometry or use the deterministic routing helper."""

from ..blind.workorder import canonical
from ..filterbench.project import Project
from . import assembly, decoder, matrix


def base():
    # A job-independent carrier description for isolated workers. No example answer.
    return Project(
        assembly.PATHS.copy(),
        {"carrier.json": canonical(dict(rows=3, columns=3, pitch_um=1270, board=[76, 60]))},
        {},
    )


def project(slots, diodes, actions, wires=None, table=None):
    if wires is None:
        from . import router

        wires = router.route(assembly.plan(slots, diodes)[-1])
    if table is None:
        table = decoder.synthesize(slots, diodes, actions)
    return {**assembly.emit(slots, diodes, wires), decoder.FILE: decoder.emit(table)}


def design(pair, arm):
    matrix.actions(pair)
    if arm == "single":
        return matrix.strong(pair)
    if arm == "fixed":
        return [0, 1, 4, 3, 2, 5, 6, 7, 8], [int(k in (3, 8)) for k in range(9)]
    if arm == "dual":
        slots = list(range(9))
        one = [int(k in (0, 8)) for k in range(9)]
        if matrix.evaluate(slots, one, pair)["ok"]:
            return slots, one
        slots[2], slots[3] = slots[3], slots[2]
        return slots, [int(k in (4, 7)) for k in range(9)]
    if arm == "bare":
        return list(range(9)), [0] * 9
    raise ValueError("arm")
