"""Keep verified priority corrections and diversify when measured lengths go flat."""

from . import refine, search


def stalled(history):
    if len(history) < 2:
        return False
    replies = [r for _, r in history[-2:]]
    return (
        all(r["stage"] == "grade" and r["failed"] == ["skew"] for r in replies)
        and replies[0]["lengths_mm"] == replies[1]["lengths_mm"]
    )


def spread(view, batch, history, anchor, reply):
    """Use the most distant remaining neutral offset for the shorter channel."""
    lengths = reply["lengths_mm"]
    i = int(lengths[1] < lengths[0])
    blocked, _ = search.placement_memory(view, batch, history)
    seen = [tuple(p["ab"[i]]) for p, _ in history]
    offsets = {tuple(c["ab"[i]]) for c in search.shortlist(view, "neutral")["choices"]}
    rejected = {
        (tuple(p["a"]), tuple(p["b"]))
        for p, r in zip(batch["sites"], batch["reply"]["placement_problems"], strict=True)
        if r
    }
    pools = [list(search.options(view, j)) for j in range(2)]
    pools[1 - i] = [o for o in pools[1 - i] if list(o.offset) == anchor["ab"[1 - i]]]
    candidates = []
    for pair in search.pairs(view, pools):
        key = pair[0].offset, pair[1].offset
        if key in rejected or key[i] not in offsets or key[i] in seen or (i, key[i]) in blocked:
            continue
        gap = min(sum((x - y) ** 2 for x, y in zip(key[i], s, strict=True)) for s in seen)
        candidates.append((-gap, key))
    if candidates:
        a, b = min(candidates)[1]
        return dict(a=list(a), b=list(b), order=list(anchor["order"]))
    return None


def violates_priority(history, anchor, candidate):
    """Retain a precedence only when the reordered pair subsequently reached grading."""
    for p, r in history:
        if r["stage"] != "routing" or p["a"] != anchor["a"] or p["b"] != anchor["b"]:
            continue
        net = r["failed_net"]
        for blocker in r["blocking_indices"]:
            if anchor["order"].index(net) < anchor["order"].index(blocker) and candidate[
                "order"
            ].index(net) > candidate["order"].index(blocker):
                return True
    return False


def revise(view, batch, history, original):
    best = refine.incumbent(history)
    if not best or not history[-1][1]["remaining"]:
        return original
    anchor, reply = best
    if stalled(history):
        other = spread(view, batch, history, anchor, reply)
        if other:
            return other
    if original and violates_priority(history, anchor, original):
        replacement = refine.refinement(view, batch, history)
        if replacement:
            return replacement
        reordered = dict(original, order=list(anchor["order"]))
        if all(p != reordered for p, _ in history):
            return reordered
    return original
