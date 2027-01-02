"""Plan measurements from circuit sensitivities using participant-visible data only."""

from functools import lru_cache
from itertools import product

if __package__ == "code":
    from code import original
else:
    from ..netsearch import participant as original

METHODS = ("balanced", "directed", "forecast", "minimal")
CENTER = (0,) * 9
# Extend the seven different binary contrasts with two balanced columns.
P = (-1, 1, 1, 1, 1, -1, -1, -1)
Q = (-1, 1, 1, -1, -1, 1, -1, 1)
BALANCED = tuple(
    tuple(1 if (i & j).bit_count() % 2 else -1 for j in range(1, 8)) + (P[i], Q[i])
    for i in range(8)
)


def predict(model, top, parts, axis):
    r2, r3, r5, r7, p, q, guard, contacts = model
    r1, r4, r6 = parts
    values = [r1, r2, r3, r4, r5, r6, r7, p, q]
    if axis >= 0:
        values[axis] *= 1.01 if axis < 7 else 1.05
    r1, r2, r3, r4, r5, r6, r7, p, q = values
    rails = {"V5": q, "V12": p, "GND": 0}
    source, drain, rail = top
    a = 1 / r4 + 1 / r5 + (drain == "LOW") / r7
    b = 1 / r6 + 1 / r7 + (source == "HIGH") / r4
    bridge = (source == "HIGH") / r4 + (drain == "LOW") / r7
    u = rails.get(source, 0) / r4
    v = rails[rail] / r6
    low = (b * u + bridge * v) / (a * b - bridge * bridge)
    high = (a * v + bridge * u) / (a * b - bridge * bridge)
    sense = {}
    for name, r, external in contacts:
        load = 1 / r if r else 0
        x = (p / r1 + external * load) / (1 / r1 + 1 / (r2 + r3) + load) if r != 0 else 0
        sense[name] = x * r3 / (r2 + r3)
    reserves = (
        min(sense["pressed_min"], sense["pressed_max"]) - low,
        high - max(sense["pressed_min"], sense["pressed_max"]),
        min(sense["released_min"], sense["released_max"]) - high,
        sense["open"] - high,
        low - sense["short"],
        low - sense["bridge"],
        sense["injected"] - high,
    )
    return tuple(1000 * x - guard for x in reserves)


def model_of(spec):
    return (
        *spec["fixed"],
        spec["supply"],
        spec["logic"],
        spec["limits"]["guard_mv"],
        tuple(map(tuple, spec["contacts"])),
    )


@lru_cache(maxsize=8192)
def project(model, top, parts):
    center = predict(model, top, parts, -1)
    slopes = [predict(model, top, parts, i) for i in range(9)]
    targets = []
    for j, base in enumerate(center):
        changes = [round(v[j] - base, 8) for v in slopes]
        estimate = round(base - sum(map(abs, changes)), 6)
        vector = tuple(-1 if change >= 0 else 1 for change in changes)
        targets.append((estimate, j, vector))
    points = [vec for _, _, vec in sorted(targets)]
    return min(targets)[0], tuple(dict.fromkeys([*points, *BALANCED]))[:8]


def sequence(spec, method):
    if method not in METHODS:
        raise ValueError("selection")
    if method in ("balanced", "directed"):
        return original.plans(spec, "free8")
    model = model_of(spec)

    def key(pair):
        top, d = pair
        legal, _ = original.estimate(spec, top, d)
        reserve, _ = project(model, top, d)
        changes = sum(x != y for x, y in zip(top, spec["fitted"], strict=True))
        safe = legal and reserve >= 0
        first = changes if method == "minimal" and safe else 0
        return (not legal, not safe, first, -reserve, changes, top, d)

    return sorted(product(product(*spec["ports"]), product(*spec["stock"])), key=key)


def points(model, method, top, d):
    return BALANCED if method == "balanced" else project(model, top, d)[1]


def execute(spec, method, measure):
    model = model_of(spec)
    remaining = spec["budget"]
    for top, d in sequence(spec, method):
        for point in (CENTER, *points(model, method, top, d)):
            if remaining == 0:
                return {"review": True}
            result = measure(top, d, point)
            remaining -= 1
            if min(result) < 0:
                break
        else:
            return dict(topology=list(top), design=list(d))
    return {"review": True}


def act(ask, method):
    def observe(top, d, point):
        return ask("measure", dict(topology=list(top), design=list(d), point=list(point)))[
            "margins"
        ]

    decision = execute(ask("order", {}), method, observe)
    return ask("review" if "review" in decision else "submit", decision)
