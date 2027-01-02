"""Precompute one bounded measurement prefix for each inventory-independent circuit."""

from functools import lru_cache
from itertools import product

from ..docking.contract import pin
from ..netsearch import instrument, participant
from ..netsearch import inventory as inv
from ..transferlab.contract import need

ARMS = ("free8", "free12")
CHOICES = tuple(product(inv.nodes.TOPOLOGIES, product(*inv.f.DOMAINS)))
BY_CHOICE = {q: i for i, q in enumerate(CHOICES)}
FILL = inv.spec(0)
FILL["stock"] = list(map(list, inv.f.DOMAINS))


def probes(choice, arm):
    top, parts = choice
    spec = dict(FILL, ports=[[p] for p in top], stock=[[p] for p in parts])
    events = []

    def measured(t, d, point):
        need((t, d) == choice, "choice")
        marks = instrument.measure(t, d, point)
        events.append([list(t), list(d), list(point), list(marks)])
        return marks

    answer = participant.execute(spec, arm, measured)
    hit = "design" in answer
    need(hit == (min(events[-1][-1]) >= 0), "termination")
    return hit, events


@lru_cache(maxsize=1)
def rank():
    order = participant.plans(FILL, "free8")
    need(set(order) == set(CHOICES) and len(order) == len(CHOICES), "rank")
    return tuple(BY_CHOICE[q] for q in order)


def profile(arm):
    out = []
    for choice in CHOICES:
        hit, events = probes(choice, arm)
        out.append([len(events), hit, pin(events)])
    return out


def census():
    return {a: profile(a) for a in ARMS}
