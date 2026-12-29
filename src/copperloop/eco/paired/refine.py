"""Retain a routable incumbent and change only its shorter channel after a skew miss."""

from . import search


def incumbent(history):
    graded = [(p, r) for p, r in history if r["stage"] == "grade" and r["failed"] == ["skew"]]
    return min(graded, key=lambda item: item[1]["skew_mm"], default=None)


def refinement(view, batch, history):
    best = incumbent(history)
    if best is None or not history[-1][1]["remaining"]:
        return None
    anchor, reply = best
    lengths = reply["lengths_mm"]
    i = int(lengths[1] < lengths[0])
    axis = "ab"[i]
    fixed = "ab"[1 - i]
    neutral = search.shortlist(view, "neutral")["choices"]
    suggested = {(tuple(c["a"]), tuple(c["b"])) for c in neutral}
    offsets = {tuple(c[axis]) for c in neutral + batch["search"]["choices"]}
    blocked, clear = search.placement_memory(view, batch, history)
    tried = {(tuple(p["a"]), tuple(p["b"])) for p, _ in history}
    tried.update(
        (tuple(p["a"]), tuple(p["b"]))
        for p, r in zip(batch["sites"], batch["reply"]["placement_problems"], strict=True)
        if r
    )
    for p, r in history:
        if r["stage"] == "routing" and not r["blocking_indices"]:
            failed = (r["failed_net"] - 1) // 2
            blocked.add((failed, tuple(p["ab"[failed]])))
    axes = [{o.offset: o for o in search.options(view, j)} for j in range(2)]
    current = axes[i].get(tuple(anchor[axis]))
    other = axes[1 - i].get(tuple(anchor[fixed]))
    if not current or not other:
        return None
    pool = [o for d, o in axes[i].items() if d in offsets and (i, d) not in blocked]
    pools = [pool, [other]] if i == 0 else [[other], pool]
    ranked = []
    for pair in search.pairs(view, pools):
        key = pair[0].offset, pair[1].offset
        if key in tried:
            continue
        # Prefer known clear pairs, then intact shortlist pairs, then recombinations.
        tier = 0 if key in clear else 1 if key in suggested else 2
        prediction = lengths[i] + pair[i].length - current.length
        cost = abs(prediction - lengths[1 - i]) + 5 * max(0, prediction - view["order"]["length"])
        movement = sum((x - y) ** 2 for x, y in zip(current.offset, key[i], strict=True))
        ranked.append((tier, round(cost, 5), movement, key))
    if not ranked:
        return None
    a, b = min(ranked)[-1]
    return dict(a=list(a), b=list(b), order=list(anchor["order"]))
