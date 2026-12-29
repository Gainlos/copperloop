"""Estimate channel budgets from the public observation only. No PCB access."""

from dataclasses import dataclass
from itertools import product
from math import hypot, sqrt
from statistics import median
from typing import Literal

Goal = Literal["A", "B", "neutral"]


@dataclass(frozen=True)
class Option:
    offset: tuple[int, int]
    body: tuple
    spans: tuple
    length: float
    exposed: float


def intersects(a, b):
    return a[0] <= b[2] and a[1] <= b[3] and b[0] <= a[2] and b[1] <= a[3]


def distance(point, rect):
    x, y = point
    return hypot(max(0, rect[0] - x, x - rect[2]), max(0, rect[1] - y, y - rect[3]))


def estimate(p, q, slots, radius):
    """Interpolate between diagonal and rectilinear travel. Allow for a fixture detour."""
    dx, dy = (abs(a - b) for a, b in zip(p, q, strict=True))
    if dy > dx:
        p, q = p[::-1], q[::-1]
        slots = [(y, x, v, u) for x, y, u, v in slots]
        dx, dy = dy, dx
    if p[0] > q[0]:
        p, q = q, p
    extra = 0
    for x, y, u, v in slots:
        if not (p[0] < x - radius and u + radius < q[0]):
            continue
        # Evaluate both ways around a slot spanning the direct corridor.
        lo, hi = sorted((p[1], q[1]))
        if lo <= v + radius and hi >= y - radius:
            extra = max(extra, min(2 * max(0, lo - y + radius), 2 * max(0, v + radius - hi)))
    return dx + dy - (2 - sqrt(2)) * min(dx, dy) / 2 + extra


def endpoints(view, i):
    ref = view["order"]["start"][i // 2][0]
    points = view["pins"][i]
    fixed, moving = sorted(points, key=lambda s: s.startswith(ref + "."))
    return points[fixed], points[moving]


def options(view, idx):
    o = view["order"]
    step = o["grid_mm"]
    radius = o["gap_mm"] + o["width"] / 2
    bound = o["window"]
    slots = o["slots"]
    pins = [endpoints(view, i) for i in range(4)]
    for delta in product(range(-8, 9), repeat=2):
        if not any(delta):
            continue

        def shift(coords, offset=delta):
            return tuple(round(x + step * offset[i % 2], 6) for i, x in enumerate(coords))

        body = shift(view["bodies"][idx])
        if any(body[i] < bound[i] or body[i + 2] > bound[i + 2] for i in range(2)):
            continue
        if any(intersects(body, s) for s in slots):
            continue
        if min(distance(p, body) for p, _ in pins) < radius:
            continue
        spans = []
        for i in range(idx * 2, idx * 2 + 2):
            fixed, pad = pins[i]
            spans.append(estimate(fixed, shift(pad), slots, radius))
        length = sum(spans) + sum(view["fixed_length_mm"][2 * idx : 2 * idx + 2])
        exposed = min(
            distance(shift(pins[i][1]), s) for i in range(idx * 2, idx * 2 + 2) for s in slots
        )
        yield Option(delta, body, tuple(spans), length, exposed)


def pairs(view, pools):
    """Avoid overlap and preserve at least half the original projected separation."""
    o = view["order"]
    _, x, y, _ = o["start"][0]
    _, u, v, _ = o["start"][1]
    for a, b in product(*pools):
        if intersects(a.body, b.body):
            continue
        change = sum(
            (base + (da - db) * o["grid_mm"]) * base
            for base, da, db in zip((x - u, y - v), a.offset, b.offset, strict=True)
        )
        if change >= ((x - u) ** 2 + (y - v) ** 2) / 2:
            yield a, b


def suggestion(a, b):
    spans = a.spans + b.spans
    return dict(
        a=list(a.offset),
        b=list(b.offset),
        estimate_mm=[round(a.length, 4), round(b.length, 4)],
        longest_first=sorted(range(1, 5), key=lambda i: -spans[i - 1]),
    )


def shortlist(view, goal: Goal):
    o = view["order"]
    cap, skew = o["length"], o["skew"]
    pools = [list(options(view, i)) for i in range(2)]
    pool = list(pairs(view, pools))
    eligible = len(pool)
    choices = []
    # Hedge missed detours and keep spatially distinct, nominally balanced alternatives.
    bias = {"A": -1, "B": 1, "neutral": 0}[goal]
    for side in (bias, 0, 1, -1, 0, 0):

        def rank(pair, side=side):
            a, b = pair
            diff = abs(a.length - b.length)
            longest = max(a.length, b.length)
            risk = max(0, longest - cap) + max(0, diff - skew)
            loss = 5 * risk + abs(a.length - b.length - side * skew / 2) + 0.25 * longest
            loss += max(0, o["gap_mm"] + o["width"] - min(a.exposed, b.exposed))
            loss += o["grid_mm"] * (hypot(*a.offset) + hypot(*b.offset)) / 12
            return round(loss, 6), sum(v * v for v in a.offset + b.offset)

        if not pool:
            break
        a, b = min(pool, key=rank)
        choices.append(suggestion(a, b))
        pool = [
            (c, d)
            for c, d in pool
            if sum(
                abs(u - v) for u, v in zip(a.offset + b.offset, c.offset + d.offset, strict=True)
            )
            >= 3
        ]
    return dict(
        goal=goal, screened=len(pools[0]) * len(pools[1]), eligible=eligible, choices=choices
    )


def placement_memory(view, batch, history):
    """Separate per-component conflicts from interactions involving both moving parts."""
    fixed_bad = set()
    clear = set()
    refs = [r[0] for r in view["order"]["start"]]
    observations = list(zip(batch["sites"], batch["reply"]["placement_problems"], strict=True))
    observations.extend((p, r["problems"]) for p, r in history if r["stage"] == "placement")
    for site, problems in observations:
        key = tuple(site["a"]), tuple(site["b"])
        if not problems:
            clear.add(key)
        for i, ref in enumerate(refs):
            fixed_hit = any(
                ref in pair and any(r not in refs for r in pair)
                for pair in problems.get("overlaps", [])
            )
            copper_hit = any(
                r == ref and kind != "pad" for r, kind, _ in problems.get("pad_clearance", [])
            )
            if fixed_hit or copper_hit:
                fixed_bad.add((i, key[i]))
    return fixed_bad, clear


def next_hint(view, batch, history):
    """Use only the public batch and (proposal, returned feedback) pairs."""
    last, result = history[-1]
    if not result["remaining"]:
        return None
    if result["stage"] == "routing" and result["blocking_indices"]:
        first = result["failed_net"]
        change = dict(last, order=[first, *(i for i in last["order"] if i != first)])
        if change not in [p for p, _ in history]:
            return dict(
                reason="promote_blocked_net",
                proposal=change,
                placement_probed=dict(a=last["a"], b=last["b"]) in batch["sites"],
            )
    o = view["order"]
    axes = [{opt.offset: opt for opt in options(view, i)} for i in range(2)]
    corrections = []
    for i, name in enumerate(("a", "b")):
        residuals = []
        for proposal, reply in history:
            opt = axes[i].get(tuple(proposal[name]))
            if opt and reply["stage"] == "grade":
                residuals.append(reply["lengths_mm"][i] - opt.length)
        corrections.append(round(median(residuals), 4) if residuals else 0.0)
    tried = [(tuple(p["a"]), tuple(p["b"])) for p, _ in history]
    blocked, clear = placement_memory(view, batch, history)
    probed = {(tuple(s["a"]), tuple(s["b"])) for s in batch["sites"]}
    bad = probed - clear
    blocked |= {
        ((r["failed_net"] - 1) // 2, tuple(p["a" if r["failed_net"] <= 2 else "b"]))
        for p, r in history
        if r["stage"] == "routing" and not r["blocking_indices"]
    }
    cap, skew = o["length"], o["skew"]
    best = None
    count = 0

    def available(key):
        return (
            key not in tried
            and key not in bad
            and (0, key[0]) not in blocked
            and (1, key[1]) not in blocked
        )

    # Explore vetted alternatives first. Only extrapolate after those have run out.
    vetted = [(axes[0][a], axes[1][b]) for a, b in sorted(clear) if available((a, b))]
    for a, b in vetted or pairs(view, [p.values() for p in axes]):
        key = a.offset, b.offset
        if not available(key):
            continue
        count += 1
        lengths = [round(a.length + corrections[0], 4), round(b.length + corrections[1], 4)]
        worst = max(lengths)
        diff = abs(lengths[0] - lengths[1])
        over = max(0, worst - cap) + max(0, diff - skew)
        loss = 5 * over + diff + max(0, worst - cap + skew / 2) + 0.1 * worst
        if result["stage"] == "grade":
            # Break ties by exploring a different position for the offending channel.
            i = int(result["lengths_mm"][1] > result["lengths_mm"][0])
            if "length" not in result["failed"]:
                i = 1 - i
            separation = min(
                hypot(*(u - v for u, v in zip(key[i], t[i], strict=True))) for t in tried
            )
            loss += o["grid_mm"] / (1 + separation)
        # At equal length estimates favour a wider approach to the nearest fixture.
        rank = (
            round(loss, 6),
            -round(a.exposed + b.exposed, 5),
            sum(v * v for v in a.offset + b.offset),
        )
        if best is None or rank < best[0]:
            best = rank, a, b, lengths, key in clear
    if best is None:
        return None
    _, a, b, lengths, checked = best
    c = suggestion(a, b)
    return dict(
        reason="update_lengths" if result["stage"] == "grade" else "change_sites",
        reranked=count,
        correction_mm=corrections,
        estimate_mm=lengths,
        placement_probed=checked,
        proposal=dict(a=c["a"], b=c["b"], order=c["longest_first"]),
    )
