"""Prefer a measured geometric change without access to acceptance labels."""

from itertools import product

from ..stockplan import client

ARMS = ("forecast", "minimal", "length", "holes", "headroom")
PREFERENCE = 50.0


def choices(spec, method, costs):
    if method in ("forecast", "minimal"):
        return client.sequence(spec, method)
    if method not in ARMS:
        raise ValueError("method")
    model = client.model_of(spec)

    def key(item):
        top, d = item
        length, holes = costs[top]
        legal, _ = client.original.estimate(spec, top, d)
        forecast, _ = client.project(model, top, d)
        qualified = legal and forecast >= 0
        price = (holes, length) if method == "holes" else (length, holes)
        changes = sum(a != b for a, b in zip(spec["fitted"], top, strict=True))
        return (
            not legal,
            not qualified,
            method == "headroom" and forecast < PREFERENCE,
            price if qualified else (0, 0),
            -forecast,
            changes,
            top,
            d,
        )

    return sorted(product(product(*spec["ports"]), product(*spec["stock"])), key=key)


def execute(spec, method, costs, measure):
    model = client.model_of(spec)
    remaining = spec["budget"]
    for top, d in choices(spec, method, costs):
        points = client.points(model, "directed", top, d)
        for p in (client.CENTER, *points):
            if remaining == 0:
                return {"review": True}
            remaining -= 1
            if min(measure(top, d, p)) < 0:
                break
        else:
            return dict(topology=list(top), design=list(d))
    return {"review": True}
