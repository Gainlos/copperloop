"""Public catalog, independent work-order facts, and disjoint information budgets."""

from itertools import product

from ..comparator import circuit, orders
from ..transferlab.contract import need

ARMS = ("guess", "sites", "permission", "unscoped", "adaptive", "complete")
LIMITS = dict(guess=0, sites=2, permission=2, unscoped=2, adaptive=2, complete=3)
QUESTIONS = {"scope": 0, "station": 0, "permit": 1}
STATIONS = ("left", "eco")
TARGETS = (*STATIONS, "common")
# The three public calls each have their own circuit-search cap.
EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
SCOPE = {
    "type": "object",
    "properties": {"target": {"type": "string", "enum": list(TARGETS)}},
    "required": ["target"],
    "additionalProperties": False,
}
SCHEMAS = {k: EMPTY for k in ("brief", *QUESTIONS)} | {"select_parts": SCOPE}


def world(scope, station, permit):
    answers = dict(scope=scope, station=station, permit=permit)
    if scope == "single":
        return dict(answers=answers, decision=station, required=["scope", "station"])
    return dict(
        answers=answers,
        decision="split" if permit == "allow" else "review",
        required=["scope", "permit"],
    )


def roster():
    return {
        f"W{n}": world(*triple)
        for n, triple in enumerate(product(("single", "both"), STATIONS, ("deny", "allow")), 1)
    }


def brief(arm):
    need(type(arm) is str and arm in ARMS, "strategy")
    return dict(
        strategy=arm,
        max_questions=LIMITS[arm],
        max_searches=3,
        inventory=3000,
        stations={k: list(orders.FIXTURES[k]) for k in STATIONS},
        replacement=orders.TARGET,
        initial=orders.INITIAL.copy(),
        per_search=orders.BUDGET,
    )


def solve(target):
    need(target in TARGETS, "selection_target")
    tags = STATIONS if target == "common" else (target,)
    result = circuit.solve_input(
        dict(
            mode="joint",
            initial=orders.INITIAL.copy(),
            budget=orders.BUDGET,
            loads=[list(orders.FIXTURES[k]) for k in tags],
        )
    )
    need(
        result["status"] == "proposed"
        or result["status"] == "review"
        and result["work"]["candidates"] == 3000,
        "incomplete_selection",
    )
    return {k: result[k] for k in ("status", "design", "work")}


class Service:
    """All lookups of public components are independent of the hidden facts."""

    def __init__(self, arm, answers, catalog):
        self.arm = arm
        self.answers = answers
        self.catalog = catalog
        self.started = False
        self.seen = []
        self.searches = []

    def query(self, name, args):
        need(type(name) is str and name in SCHEMAS and type(args) is dict, "query_shape")
        if name == "brief":
            need(not self.started and not args, "brief_once")
            self.started = True
            return brief(self.arm)
        need(self.started, "request_first")
        if name == "select_parts":
            need(
                args.keys() == {"target"}
                and type(args["target"]) is str
                and args["target"] in TARGETS,
                "selection_shape",
            )
            target = args["target"]
            need(target not in self.searches and len(self.searches) < 3, "selection_budget")
            self.searches.append(target)
            return self.catalog[target]
        need(
            not args and name not in self.seen and len(self.seen) < LIMITS[self.arm],
            "question_budget",
        )
        self.seen.append(name)
        return dict(answer=self.answers[name])
