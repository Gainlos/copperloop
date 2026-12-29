"""Turn across the dominant motion axis after a copper-only rejection."""

from . import persistence, search


def change(view, batch, history):
    if len(history) < 3:
        return None
    last, reply = history[-1]
    if reply["stage"] != "placement" or reply["remaining"] != 1 or last["a"] != last["b"]:
        return None
    problems = reply["problems"]
    if set(problems) != {"pad_clearance"} or not problems["pad_clearance"]:
        return None
    if any(kind not in ("via", "track") for _, kind, _ in problems["pad_clearance"]):
        return None
    dx, dy = map(abs, last["a"])
    if dx == dy or last != persistence.escape(view, batch, history[:-1]):
        return None

    # Search both signs along the transverse axis. The fixture can require
    # more travel in this direction. Stay below the original independent move.
    previous = history[-2][0]
    cap = sum(t * t for t in previous["a"] + previous["b"])
    blocked, _ = search.placement_memory(view, batch, history)
    tried = {(tuple(p["a"]), tuple(p["b"])) for p, _ in history}
    tried.update((tuple(p["a"]), tuple(p["b"])) for p in batch["sites"])
    main_axis = 0 if dx > dy else 1
    pools = [
        [
            o
            for o in search.options(view, i)
            if o.offset[main_axis] == 0 and (i, o.offset) not in blocked
        ]
        for i in range(2)
    ]
    ranked = []
    for a, b in search.pairs(view, pools):
        if a.offset != b.offset or (a.offset, b.offset) in tried:
            continue
        travel = 2 * sum(x * x for x in a.offset)
        if travel < cap:
            ranked.append(
                (travel, abs(a.length - b.length), max(a.length, b.length), a.offset, a, b)
            )
    if not ranked:
        return None
    *_, a, b = min(ranked)
    c = search.suggestion(a, b)
    return dict(a=c["a"], b=c["b"], order=c["longest_first"])
