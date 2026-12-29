"""Spatial extrapolation from repeated collisions, using only the six probe responses."""

from collections import defaultdict
from itertools import product

from . import fallback, search

CORNERS = tuple(product((-4, 4), repeat=2))
DIRECTIONS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def locations(view):
    """Six sites at the closest distinct positions of one part to each test anchor."""
    pools = [list(search.options(view, i)) for i in range(2)]
    best = [{}, {}]
    for pair in search.pairs(view, pools):
        score = fallback.rank(view["order"], *pair)
        for i, opt in enumerate(pair):
            entry = best[i].get(opt.offset)
            if entry is None or score < entry[0]:
                best[i][opt.offset] = score, pair
    for i, part in enumerate(("a", "b")):
        for x, y in CORNERS:

            def order(offset, x=x, y=y, table=best[i]):
                return (offset[0] - x) ** 2 + (offset[1] - y) ** 2, table[offset][0], offset

            choices = [
                search.suggestion(*best[i][offset][1]) for offset in sorted(best[i], key=order)[:6]
            ]
            yield dict(part=part, center=[x, y], choices=choices)


def edges(view, batch):
    """One step beyond two adjacent hits on the SAME moving and fixed pair."""
    refs = [s[0] for s in view["order"]["start"]]
    hits = defaultdict(set)
    for site, problem in zip(batch["sites"], batch["reply"]["placement_problems"], strict=True):
        for p, q in problem.get("overlaps", []):
            if (p in refs) == (q in refs):
                continue
            part, fixed = (p, q) if p in refs else (q, p)
            i = refs.index(part)
            hits[i, fixed].add(tuple(site["ab"[i]]))
    risks = set()
    for (i, _), points in hits.items():
        for x, y in points:
            for dx, dy in DIRECTIONS:
                if (x - dx, y - dy) in points and (x + dx, y + dy) not in points:
                    risks.add((i, (x + dx, y + dy)))
    return risks


def choose(view, batch, arm):
    """For all-blocked batches, charge a grid step for each exposed part."""
    result = dict(search=batch["search"], **batch["reply"])
    if arm == "exact" or not all(result["placement_problems"]):
        return fallback.choose(view, result, "rescue")["proposal"]
    risks = edges(view, batch)
    if not risks:
        return fallback.choose(view, result, "rescue")["proposal"]
    blocked, _ = search.placement_memory(view, batch, [])
    tried = {(tuple(p["a"]), tuple(p["b"])) for p in batch["sites"]}
    pools = [[o for o in search.options(view, i) if (i, o.offset) not in blocked] for i in range(2)]

    def rank(pair):
        loss, gap, travel = fallback.rank(view["order"], *pair)
        count = sum((i, opt.offset) in risks for i, opt in enumerate(pair))
        return round(loss + count * view["order"]["grid_mm"], 6), gap, travel

    pending = (p for p in search.pairs(view, pools) if (p[0].offset, p[1].offset) not in tried)
    selected = min(pending, key=rank, default=None)
    if not selected:
        return None
    c = search.suggestion(*selected)
    return dict(a=c["a"], b=c["b"], order=c["longest_first"])
