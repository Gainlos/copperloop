"""Compact rigid translations when independent moves keep hitting a fixed part."""

from . import search


def collisions(view, problems):
    movable = {r[0] for r in view["order"]["start"]}
    hits = set()
    for a, b in problems.get("overlaps", []):
        if (a in movable) != (b in movable):
            hits.add((a, b) if a in movable else (b, a))
    return hits


def repeated(view, batch, history):
    if not history:
        return set()
    last = history[-1][1]
    probes = batch["reply"]["placement_problems"]
    if not last["remaining"] or last["stage"] != "placement" or not all(probes):
        return set()
    prior = probes + [r["problems"] for _, r in history[:-1] if r["stage"] == "placement"]
    seen = set().union(*(collisions(view, p) for p in prior))
    return collisions(view, last["problems"]) & seen


def compact(view, batch, history):
    """Return the smallest legal common offset with less displacement than the failed pair."""
    if not repeated(view, batch, history):
        return None
    blocked, _ = search.placement_memory(view, batch, history)
    tried = {(tuple(p["a"]), tuple(p["b"])) for p, _ in history}
    tried.update((tuple(p["a"]), tuple(p["b"])) for p in batch["sites"])
    last = history[-1][0]
    previous = sum(x * x for x in last["a"] + last["b"])
    options = [{o.offset: o for o in search.options(view, i)} for i in range(2)]
    candidates = []
    for offset in options[0].keys() & options[1].keys():
        motion = 2 * sum(x * x for x in offset)
        if motion >= previous or (offset, offset) in tried:
            continue
        if any((i, offset) in blocked for i in range(2)):
            continue
        a, b = (axis[offset] for axis in options)
        # Equal translations preserve the initial projected separation.
        if search.intersects(a.body, b.body):
            continue
        candidates.append((motion, abs(a.length - b.length), max(a.length, b.length), offset))
    if not candidates:
        return None
    offset = min(candidates)[-1]
    c = search.suggestion(*(axis[offset] for axis in options))
    return dict(a=c["a"], b=c["b"], order=c["longest_first"])
