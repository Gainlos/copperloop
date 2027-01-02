"""Convert a soft preference into an ordering before consulting the test instrument."""

from functools import lru_cache
from itertools import product
from math import isfinite

from ..stockplan import client

MODES = ("linear", "joint")
TARGETS = (0, 25, 50, 75, 100, 150, 200, 250)


def validate(target, mode):
    if type(target) not in (int, float) or not isfinite(target) or target < 0 or mode not in MODES:
        raise ValueError("preference")


@lru_cache(maxsize=8192)
def combined(model, top, d):
    _, points = client.project(model, top, d)
    worst = []
    for row in points:
        parts = tuple(x * (1 + row[j] * 0.01) for x, j in zip(d, (0, 3, 5), strict=True))
        fixed = tuple(x * (1 + row[j] * 0.01) for x, j in zip(model[:4], (1, 2, 4, 6), strict=True))
        changed = (
            *fixed,
            model[4] * (1 + row[7] * 0.05),
            model[5] * (1 + row[8] * 0.05),
            *model[6:],
        )
        worst.append(min(client.predict(changed, top, parts, -1)))
    return round(min(worst), 6)


@lru_cache(maxsize=8192)
def prediction(model, top, d, mode):
    if mode == "linear":
        return client.project(model, top, d)[0]
    if mode == "joint":
        return combined(model, top, d)
    raise ValueError("method")


def choices(spec, target, mode, prices):
    validate(target, mode)
    model = client.model_of(spec)

    def key(pair):
        top, d = pair
        legal, _ = client.original.estimate(spec, top, d)
        mv = prediction(model, top, d, mode)
        qualified = legal and mv >= 0
        changes = sum(a != b for a, b in zip(spec["fitted"], top, strict=True))
        return (
            not legal,
            not qualified,
            mv < target,
            prices[top] if qualified else (0, 0),
            -mv,
            changes,
            top,
            d,
        )

    return sorted(product(product(*spec["ports"]), product(*spec["stock"])), key=key)


def execute(spec, target, mode, prices, read):
    model = client.model_of(spec)
    remaining = spec["budget"]
    for top, d in choices(spec, target, mode, prices):
        for pt in (client.CENTER, *client.project(model, top, d)[1]):
            if not remaining:
                return {"review": True}
            remaining -= 1
            if min(read(top, d, pt)) < 0:
                break
        else:
            return dict(topology=list(top), design=list(d))
    return {"review": True}
