"""Matched demands, one submission. Compare straight wiring, first feasible and routed search."""

from itertools import combinations

from ..chord import assembly, decoder, matrix, router
from ..chord.study import pin
from ..transferlab.contract import need
from . import estimate, solver
from . import orders as o


def standalone(slots, diodes, actions):
    return len({matrix.signature(slots, diodes, a) for a in actions}) == len(actions)


def stay(groups, split):
    slots = list(range(9))
    demands = [o.actions([pair]) for pair in groups] if split else [o.actions(groups)]
    inspected = 0
    for n in (0, 1, 2):
        for sites in combinations(slots, n):
            inspected += 1
            parts = [int(k in sites) for k in slots]
            if all(standalone(slots, parts, target) for target in demands):
                return [(slots, parts)], inspected
    return [], inspected


def diverse(groups, count):
    """Use one physical labeling from each of six different digital orbits."""
    choices = []
    for layout, diodes in solver.iter_feasible(groups, count):
        slots, parts = estimate.rank(solver.expand(layout, diodes), 1)[0]
        choices.append((slots, parts))
    return estimate.rank(choices, o.SEARCH)


def options(groups, arm):
    need(arm in o.ARMS, "policy")
    o.actions(groups)
    if arm in ("keep", "separate"):
        choices, checked = stay(groups, arm == "separate")
        return dict(
            state="route" if choices else "needs_redesign", inspected=checked, choices=choices
        )
    solution = solver.solve(groups)
    count = solution["minimum"]
    if count is None:
        return dict(state="no_solution", inspected=solution["layouts"], choices=[])
    if arm == "first":
        first = solution["witness"]
        choices = [(first["slots"], first["diodes"])]
    elif arm == "diverse":
        choices = diverse(groups, count)
    else:
        choices = estimate.rank_orbits(
            solver.iter_feasible(groups, count), 1 if arm == "lower" else o.SEARCH
        )
    return dict(state="route", inspected=solution["layouts"], choices=choices)


def wire(slots, diodes):
    layout = router.route(assembly.plan(slots, diodes)[-1])
    length = sum(abs(x - a) + abs(y - b) for _, _, x, y, a, b in layout["tracks"])
    lower = estimate.lower(slots, diodes)
    vias = len(layout["vias"])
    need(lower <= length, "bound_broken")
    return dict(
        slots=slots,
        diodes=diodes,
        lower=lower,
        length=length,
        vias=vias,
        cost=length + o.VIA * vias,
        wires=layout,
    )


def choose(candidates):
    return min(
        candidates, key=lambda r: (r["cost"], r["vias"], r["length"], r["slots"], r["diodes"])
    )


def propose(groups, arm, cache):
    spec = options(groups, arm)
    candidates = []
    for slots, diodes in spec.pop("choices"):
        key = pin([slots, diodes])
        if key not in cache:
            cache[key] = wire(slots, diodes)
        candidates.append(cache[key])
    need(len(candidates) <= o.SEARCH, "routing_allowance")
    row = dict(
        **spec,
        attempts=[
            {k: v for k, v in r.items() if k != "wires"} | dict(route=pin(r["wires"]))
            for r in candidates
        ],
    )
    if not candidates:
        return dict(**row, winner=None), None
    winner = choose(candidates)
    table = decoder.synthesize(winner["slots"], winner["diodes"], o.actions(groups))
    return dict(**row, winner=candidates.index(winner), decoder=pin(table)), (winner, table)
