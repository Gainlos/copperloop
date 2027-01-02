"""Build local development workloads and conceal full endpoint grades."""

from functools import lru_cache
from itertools import product

from ..leverlab import fixture as lever
from ..servicebench import policy as hub
from ..stresstest import study
from ..transferlab.contract import need

LEVELS = (lever.FEED, lever.DIVIDER, lever.DIVIDER)
STOCK = tuple(sorted(hub.STOCK))
DOMAINS = {"lever": LEVELS, "hub": (STOCK,) * 6}
BUDGETS = (12, 20, 28)


def levels(family, parts):
    return tuple(values.index(v) for values, v in zip(DOMAINS[family], parts, strict=True))


def parts(family, choice):
    return tuple(values[v] for values, v in zip(DOMAINS[family], choice, strict=True))


def statement(case, budget):
    family, name, start = case
    base = start if family == "lever" else hub.FITTED
    return dict(
        counts=[8] * len(base),
        start=list(levels(family, start)),
        fitted=list(levels(family, base)),
        edits=3 if family == "lever" else 2,
        measurements=budget,
    )


def eligible(case):
    family, name, start = case
    if family == "lever":
        return product(*LEVELS)
    return hub.options(2)


def terminal(case, design):
    return study.adapters((*case[:2], design))[1]


@lru_cache(maxsize=14)
def solutions(name):
    family = "lever" if name == "L" else "hub"
    case = (family, name, None)
    return tuple(p for p in eligible(case) if min(terminal(case, p)) >= 0)


def benchmark():
    population = []
    for case in study.population():
        family, key, start = case
        if family == "lever" or start == hub.FITTED:
            population.append(case)
        else:
            read, truth = study.adapters(case)
            if min(truth) < 0 <= min(read(study.ORIGIN)):
                population.append(case)
    need(len(population) == 573, "population")
    return population


def cohort(case):
    if case[0] == "lever":
        return "lever"
    return "hub" if case[2] == hub.FITTED else "diagnostic"
