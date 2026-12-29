"""Spend the last submission on an equal-distance turn if the collision changes sides."""

from . import bilateral, persistence, search


def turn(view, batch, history):
    if len(history) < 3:
        return None
    last, reply = history[-1]
    if reply["stage"] != "placement" or reply["remaining"] != 1 or last["a"] != last["b"]:
        return None
    before = history[:-1]
    old_side = bilateral.involved(view, before)
    new_side = bilateral.involved(view, history)
    if len(new_side) != 1 or len(old_side) != 1 or old_side == new_side:
        return None
    if last != persistence.escape(view, batch, before):
        return None

    # Both quarter-turns preserve the last motion cost and relative placement.
    dx, dy = last["a"]
    candidates = {(-dy, dx), (dy, -dx)}
    blocked, _ = search.placement_memory(view, batch, history)
    tried = {(tuple(p["a"]), tuple(p["b"])) for p, _ in history}
    tried.update((tuple(p["a"]), tuple(p["b"])) for p in batch["sites"])
    pools = [
        {
            o.offset: o
            for o in search.options(view, i)
            if o.offset in candidates and (i, o.offset) not in blocked
        }
        for i in range(2)
    ]
    ranked = []
    for a, b in search.pairs(view, [p.values() for p in pools]):
        if a.offset != b.offset or (a.offset, b.offset) in tried:
            continue
        ranked.append((abs(a.length - b.length), max(a.length, b.length), a.offset))
    if not ranked:
        return None
    offset = min(ranked)[-1]
    c = search.suggestion(*(pool[offset] for pool in pools))
    return dict(a=c["a"], b=c["b"], order=c["longest_first"])
