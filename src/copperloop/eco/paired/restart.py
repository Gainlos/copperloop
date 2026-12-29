"""Leave a failing local neighbourhood using the public, balanced geometric shortlist."""

from .search import placement_memory, shortlist


def trigger(history):
    if not history or not history[-1][1]["remaining"]:
        return None
    last = history[-1][1]
    if last["stage"] == "placement":
        return "placement"
    if last["stage"] == "routing":
        if not last["blocking_indices"]:
            return "unblocked"
        if len(history) >= 2 and history[-2][1]["stage"] == "routing":
            return "repeated"
    return None


def alternative(view, batch, history):
    """Never probe the restart portfolio. Its chosen pair consumes a real submission."""
    if not trigger(history):
        return None
    blocked, clear = placement_memory(view, batch, history)
    seen = {(tuple(s["a"]), tuple(s["b"])) for s in batch["sites"]} - clear
    for p, r in history:
        key = tuple(p["a"]), tuple(p["b"])
        seen.add(key)
        if r["stage"] == "routing" and not r["blocking_indices"]:
            i = (r["failed_net"] - 1) // 2
            blocked.add((i, key[i]))
    for c in shortlist(view, "neutral")["choices"]:
        pos = tuple(c["a"]), tuple(c["b"])
        if pos in seen or any((i, offset) in blocked for i, offset in enumerate(pos)):
            continue
        return dict(a=c["a"], b=c["b"], order=c["longest_first"])
    return None
