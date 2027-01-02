"""Finite ordinal interface with no identifiers or candidate enumeration in responses."""

import math
from copy import deepcopy
from itertools import combinations

from ..transferlab.contract import need

LIMIT = 16
ARMS = ("hold", "sample", "walk", "linear")
LEVELS = dict(
    type="array", minItems=1, maxItems=10, items=dict(type="integer", minimum=0, maximum=255)
)


def schema(**properties):
    return dict(
        type="object", properties=properties, required=list(properties), additionalProperties=False
    )


SCHEMAS = {
    "open_order": schema(),
    "probe": schema(levels=LEVELS),
    "accept": schema(levels=LEVELS),
    "defer": schema(),
}


def size(counts, bound):
    return sum(
        math.prod(counts[i] - 1 for i in subset)
        for n in range(bound + 1)
        for subset in combinations(range(len(counts)), n)
    )


class Meter:
    def __init__(self, counts, origin, bound, callback):
        need(
            1 <= len(counts) == len(origin) <= 10
            and type(bound) is int
            and 1 <= bound <= len(origin)
            and all(type(k) is int and 1 <= k <= 256 for k in counts)
            and size(counts, bound) <= 65536,
            "space",
        )
        self.counts = tuple(counts)
        self.origin = tuple(origin)
        self.bound = bound
        self.validate(list(self.origin))
        self.callback = callback
        self.observations = {}
        self.decision = None
        self.ledger = []

    def validate(self, levels):
        need(
            type(levels) is list
            and len(levels) == len(self.counts)
            and all(type(x) is int and 0 <= x < n for x, n in zip(levels, self.counts, strict=True))
            and sum(x != y for x, y in zip(levels, self.origin, strict=True)) <= self.bound,
            "levels",
        )
        return tuple(levels)

    def read(self, point):
        values = list(self.callback(point))
        need(
            1 <= len(values) <= 32
            and all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 1e15 for x in values)
            and (point == self.origin or len(values) == len(self.observations[self.origin])),
            "unmeasurable",
        )
        self.observations[point] = values
        return values

    def ask(self, name, args):
        need(
            self.decision is None
            and name in SCHEMAS
            and (name == "open_order") == (not self.ledger)
            and type(args) is dict
            and set(args) == set(SCHEMAS[name]["properties"]),
            "sequence",
        )
        if name == "open_order":
            response = dict(
                counts=list(self.counts),
                start=list(self.origin),
                limit=self.bound,
                previews=LIMIT,
                reserves=self.read(self.origin),
            )
        elif name == "defer":
            self.decision = response = dict(deferred=True)
        else:
            point = self.validate(args["levels"])
            if name == "probe":
                need(len(self.observations) <= LIMIT and point not in self.observations, "probe")
                response = dict(reserves=self.read(point))
            else:
                need(
                    point in self.observations and min(self.observations[point]) >= 0, "unqualified"
                )
                self.decision = response = deepcopy(args)
        self.ledger.append(deepcopy(dict(name=name, args=args, reply=response)))
        return deepcopy(response)
