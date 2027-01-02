"""Public starting drawings. Names are opaque to the participant."""

from ..multiplex import study
from ..transferlab.contract import need

CARRY = ["isolated", 56, 120, 33, 150]
COUPLED = ["isolated", 39, 82, 56, 100]
MIDDLE = ["isolated", 100, 220, 12, 100]
SHUNT = ["shunt", 120, 270, 1500, 100]
CUTS = {
    tuple(CARRY): [0.145855420371, 0.473750878463, 0.802669429713],
    tuple(COUPLED): [0.146131479884, 0.470210396533, 0.795063253658],
    tuple(MIDDLE): [0.142064555735, 0.470477017495, 0.800544171549],
    tuple(SHUNT): [0.140827083699, 0.465787872983, 0.79121352282],
}
# A work order and submitted first draft. No outcome or repair recipe here.
CASES = {
    "T01": ("balanced", CARRY, 1, None, None),
    "T02": ("headroom", CARRY, 1, None, None),
    "T03": ("fault", CARRY, 1, None, None),
    "T04": ("shared", CARRY, 1, 1, None),
    "T05": ("balanced", COUPLED, 5, None, None),
    "T06": ("shared", COUPLED, 8, 3, None),
    "T07": ("shared", MIDDLE, 10, 1, None),
    "T08": ("balanced", CARRY, 1, None, [0.145855420371, 0.473750878463, 0.86]),
    "T09": ("headroom", SHUNT, 9, None, None),
    "T10": ("conflict", CARRY, 1, None, None),
}
MODES = ("keep", "nominal", "complete", "rebuild")


def initial(name):
    need(name in CASES, "unknown_case")
    order, design, left, right, cuts = CASES[name]
    sites = {"A": left}
    if right is not None:
        sites["B"] = right
    return dict(
        order=order,
        spec=study.question(order, "joint"),
        proposal=dict(
            design=list(design), positions=sites, thresholds=list(cuts or CUTS[tuple(design)])
        ),
    )
