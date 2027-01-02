"""Versioned sources. Notifications carry counters but never the current facts."""

from copy import deepcopy

from ..blind.workorder import canonical, digest
from ..dispatch import contract as c
from ..transferlab.contract import need

ARMS = ("reuse", "reload", "selective")
SOURCES = ("scope", "scope", "station", "permit", "scope", "station", "scope", "permit")
OPPOSITES = dict(single="both", both="single", left="eco", eco="left", allow="deny", deny="allow")
V1 = {k: 1 for k in c.QUESTIONS}
SCHEMAS = c.SCHEMAS | {
    "next_revision": dict(
        type="object",
        properties={"draft": {"type": "object"}},
        required=["draft"],
        additionalProperties=False,
    )
}


def scenario(name, source, flip):
    first = c.roster()[name]
    before = first["answers"]
    after = before.copy()
    withdrawn = source == "withdraw"
    versions = V1.copy()
    if not withdrawn:
        versions[source] += 1
        if flip:
            after[source] = OPPOSITES[after[source]]
    new = c.world(**after)
    if withdrawn:
        new.update(decision="withdraw", required=[])
    return dict(initial=first, final=new, notice=dict(versions=versions, withdrawn=withdrawn))


def roster():
    cases = {
        f"P{index}{letter}": scenario(f"W{index}", source, flip)
        for index, source in enumerate(SOURCES, 1)
        for letter, flip in (("a", False), ("b", True))
    }
    cases.update(
        X1=scenario("W1", "withdraw", False),
        X2=scenario("W8", "withdraw", False),
        X3=scenario("W5", "permit", True),
        X4=scenario("W7", "permit", True),
    )
    return cases


class Service:
    """One atomic transition after the initial draft. No acceptance feedback."""

    def __init__(self, event, arm, catalog):
        need(arm in ARMS, "policy")
        self.event = event
        self.arm = arm
        self.catalog = catalog
        self.started = False
        self.initial = None
        self.reads = [[], []]
        self.selections = [[], []]
        self.receipts = {}
        self.ledger = []

    def query(self, name, args):
        need(type(name) is str and name in SCHEMAS and type(args) is dict, "shape")
        step = int(self.initial is not None)
        changed = self.event["notice"]
        if name == "brief":
            need(not self.started and not args, "brief")
            self.started = True
            return c.brief("adaptive") | dict(strategy=self.arm, max_refresh=3)
        need(self.started, "missing_brief")
        if name == "next_revision":
            need(
                not step
                and set(args) == {"draft"}
                and type(args["draft"]) is dict
                and len(canonical(args["draft"])) <= 4096,
                "first_draft",
            )
            self.initial = deepcopy(args["draft"])
            return deepcopy(changed)
        need(not step or not changed["withdrawn"], "withdrawn")
        if name == "select_parts":
            key = args.get("target")
            need(
                set(args) == {"target"}
                and type(key) is str
                and key in c.TARGETS
                and all(key not in tags for tags in self.selections),
                "selection_budget",
            )
            self.selections[step].append(key)
            return deepcopy(self.catalog[key])
        need(
            not args and name not in self.reads[step] and len(self.reads[step]) < 2 + step,
            "read_budget",
        )
        self.reads[step].append(name)
        snapshot = self.event["final" if step else "initial"]
        revision = (changed["versions"] if step else V1)[name]
        value = dict(answer=snapshot["answers"][name], revision=revision)
        self.receipts[(name, revision)] = value
        self.ledger.append(dict(phase=step, source=name, response=digest(canonical(value))))
        return value.copy()
