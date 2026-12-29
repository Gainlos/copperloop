"""React to a stationary channel getting longer after its neighbour moves."""

from shapely import MultiPoint, Point

from . import search


def response(history):
    """Signed changes between two comparable, skew-only misses. No board or task IDs."""
    if len(history) < 2:
        return None
    (p, r), (q, s) = history[-2:]
    if not s["remaining"] or p["order"] != q["order"]:
        return None
    if not all(x["stage"] == "grade" and x["failed"] == ["skew"] for x in (r, s)):
        return None
    old, new = r["lengths_mm"], s["lengths_mm"]
    i = int(old[1] < old[0])
    short, long = "ab"[i], "ab"[1 - i]
    if p[short] == q[short] or p[long] != q[long] or new[i] >= new[1 - i]:
        return None
    gain = round(new[i] - old[i], 6)
    drift = round(new[1 - i] - old[1 - i], 6)
    if gain <= 0 or drift <= 0:
        return None
    return dict(
        moved=short, stationary=long, gain_mm=gain, drift_mm=drift, net_mm=round(gain - drift, 6)
    )


def joint(view, batch, history):
    """Interpolate the previously stationary part inside its observed placement hull."""
    event = response(history)
    if not event:
        return None
    key = event["stationary"]
    last = history[-1][0]
    bad, clear = search.placement_memory(view, batch, history)
    positions = {pair["ab".index(key)] for pair in clear}
    seen = {(tuple(p["a"]), tuple(p["b"])) for p, _ in history}
    seen.update({(tuple(p["a"]), tuple(p["b"])) for p in batch["sites"]} - clear)
    for p, r in history:
        if r["stage"] != "placement":
            positions.add(tuple(p[key]))
        if r["stage"] == "routing" and not r["blocking_indices"]:
            i = (r["failed_net"] - 1) // 2
            bad.add((i, tuple(p["ab"[i]])))
    if len(positions) < 2:
        return None
    hull = MultiPoint(sorted(positions)).convex_hull
    for c in search.shortlist(view, "neutral")["choices"]:
        pos = tuple(c["a"]), tuple(c["b"])
        if pos in seen or any((i, d) in bad for i, d in enumerate(pos)):
            continue
        if c[key] == last[key] or not hull.covers(Point(c[key])):
            continue
        return dict(a=c["a"], b=c["b"], order=list(last["order"]))
    return None
