"""Projection of discrete fitted values onto the frozen ordinal search interface."""

from functools import lru_cache
from itertools import product
from pathlib import Path

from ..blind.workorder import digest
from ..blindprobe import audit as hub
from ..blindprobe import instrument, participant, transfer
from ..docking.contract import pin
from ..leverboard import runner as board
from ..leverlab import fixture as f
from ..leverlab import model
from ..lineage import runtime
from ..transferlab.contract import need

LEVELS = tuple(product(range(8), repeat=3))
KEYS = tuple(f"L{i:03}" for i in range(len(LEVELS)))


def design(x):
    return tuple(axis[j] for axis, j in zip(f.DOMAINS, x, strict=True))


@lru_cache(maxsize=512)
def measurement(point):
    return tuple(model.measure(design(point)))


def meter(name):
    return instrument.Meter([8, 8, 8], LEVELS[KEYS.index(name)], 3, measurement)


def population():
    possible = [x for x in LEVELS if min(measurement(x)) >= 0]
    need(len(possible) == 27, "feasibility")
    jobs = {}
    for key, origin in zip(KEYS, LEVELS, strict=True):
        groups = {}
        for x in possible:
            distance = sum(a != b for a, b in zip(x, origin, strict=True))
            groups.setdefault(distance, []).append(LEVELS.index(x))
        minimum = min(groups)
        jobs[key] = dict(minimum=minimum, targets=groups[minimum])
    return jobs


def sample():
    rows = population()
    return [
        k
        for n in range(4)
        for k in sorted(
            [k for k, v in rows.items() if v["minimum"] == n], key=lambda k: pin(dict(lever=k))
        )[:3]
    ]


def spec(folder):
    previous = hub.protocol(folder.parent / "v87")
    board.load(folder.parent / "v89")
    need(pin(transfer.identity()) == hub.CLIENT, "client")
    return dict(
        orders=sample(),
        client=transfer.identity(),
        image=runtime.inspect(previous["image"]),
        source=board.LOCK,
        base=hub.POLICY,
        plan=digest((folder / "PLAN.md").read_bytes()),
        adapter=digest(Path(__file__).read_bytes()),
        jobs=pin(population()),
        sensors=pin([measurement(x) for x in LEVELS]),
    )


def compact(ledger):
    need(
        ledger[0]["name"] == "open_order" and all(t["name"] == "probe" for t in ledger[1:-1]),
        "steps",
    )
    last = ledger[-1]
    need(last["name"] in ("accept", "defer"), "end")
    return dict(
        points=[LEVELS.index(tuple(t["args"]["levels"])) for t in ledger[1:-1]],
        decision=None if last["name"] == "defer" else LEVELS.index(tuple(last["args"]["levels"])),
        evidence=pin(ledger),
    )


def census():
    data = {}
    for key in KEYS:
        data[key] = {}
        for arm in instrument.ARMS:
            instance = meter(key)
            participant.act(instance.ask, arm)
            data[key][arm] = compact(instance.ledger)
    return data
