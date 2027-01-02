"""Self-contained rule client. Only the tool channel supplies the specific requirements."""

from functools import reduce
from operator import and_

from . import estimate, matrix, solver


def intersection(groups):
    """Intersect separate single-pair admissible sets; never assume they compose."""
    cases = [solver._compile(solver._normalize([pair]))[1] for pair in groups]
    masks = [reduce(and_, xs) for xs in zip(*cases, strict=True)]
    layouts, _ = solver._geometry()
    for slots, _, live in solver._enumerate(layouts, masks):
        while live:
            bit = live & -live
            yield solver._board(slots, bit)
            live ^= bit


def candidates(groups, exact):
    sequence = solver.iter_feasible(groups) if exact else intersection(groups)
    # One labeling per logical orbit. The same deterministic ordering applies
    # to both feedback arms, including the first proposal.
    rows = []
    for slots, diodes in sequence:
        rows.append((sum(diodes), estimate.lower(slots, diodes), slots, diodes))
    rows.sort()
    return rows


def solve(ask):
    brief = ask("brief", {})
    groups = brief["groups"]
    stream = candidates(groups, brief["solver"] == "joint")
    already = []
    probes = skipped = 0
    for _, _, slots, diodes in stream:
        if probes >= brief["max_probes"]:
            break
        if any(
            matrix.signature(slots, diodes, a) == matrix.signature(slots, diodes, b)
            for a, b in already
        ):
            skipped += 1
            continue
        design = dict(slots=slots, diodes=diodes)
        reply = ask("probe", design)
        probes += 1
        if reply["ok"]:
            # The client owns its key map. Geometry, rendering and simulation stay on the host.
            from itertools import combinations

            table = [65535] * 512
            for n in range(4):
                for keys in combinations(range(9), n):
                    if n < 3 or any(set(pair).issubset(keys) for pair in groups):
                        table[int(matrix.signature(slots, diodes, keys), 2)] = sum(
                            1 << k for k in keys
                        )
            candidate = ask("route", dict(**design, table=table))
            choice = ask("submit", dict(ticket=candidate["ticket"]))
            return dict(action="deliver", ticket=choice["ticket"], probes=probes, skipped=skipped)
        if "first" in reply:
            already.append((reply["first"], reply["second"]))
    return dict(action="defer", probes=probes, skipped=skipped)
