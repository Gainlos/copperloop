"""Metered order without source, labels, recommendation list or grade exposure."""

from copy import deepcopy

from ..blindprobe.instrument import schema
from ..probework.instrument import POINT, reader
from ..testrepair import cases
from ..testrepair import participant as agent
from ..transferlab.contract import need

LEVELS = dict(
    type="array", minItems=3, maxItems=6, items=dict(type="integer", minimum=0, maximum=7)
)
SCHEMAS = {
    "order": schema(),
    "test": schema(levels=LEVELS, point=POINT),
    "submit": schema(levels=LEVELS),
    "review": schema(review={"type": "boolean"}),
}
KEYS = ("L118", "L168", "L177", "B01.000", "B03.022", "B05.512", "B10.000", "B11.000")
METHODS = ("nominal", "screen8", "reuse8")
BUDGET = 28


class Bench:
    def __init__(self, case):
        self.case = case
        self.spec = cases.statement(case, BUDGET)
        self.ledger = []
        self.observed = {}
        self.decision = None

    def choice(self, levels):
        need(
            type(levels) is list
            and len(levels) == len(self.spec["counts"])
            and all(type(v) is int and 0 <= v < 8 for v in levels),
            "stock range",
        )
        need(
            sum(x != y for x, y in zip(levels, self.spec["fitted"], strict=True))
            <= self.spec["edits"],
            "authorization",
        )
        return tuple(levels)

    def ask(self, name, args):
        need(
            self.decision is None
            and type(args) is dict
            and name in SCHEMAS
            and args.keys() == SCHEMAS[name]["properties"].keys(),
            "request",
        )
        need((not self.ledger) == (name == "order"), "order")
        if name == "order":
            response = self.spec
        elif name == "review":
            need(args["review"] is True and self.observed, "review")
            response = self.decision = deepcopy(args)
        else:
            selected = self.choice(args["levels"])
            if name == "test":
                point = args["point"]
                need(
                    type(point) is list
                    and len(point) == 9
                    and all(type(x) is int and -1 <= x <= 1 for x in point),
                    "axis",
                )
                key = selected, tuple(point)
                need(key not in self.observed and len(self.observed) < BUDGET, "budget")
                need(
                    key[1] == agent.CENTER or (selected, agent.CENTER) in self.observed,
                    "nominal first",
                )
                design = cases.parts(self.case[0], selected)
                values = reader((*self.case[:2], design))(key[1])
                self.observed[key] = values
                response = dict(margins=values)
            else:
                need(
                    (selected, agent.CENTER) in self.observed
                    and all(min(v) >= 0 for (c, _), v in self.observed.items() if c == selected),
                    "evidence",
                )
                response = self.decision = deepcopy(args)
        self.ledger.append(deepcopy(dict(name=name, args=args, reply=response)))
        return deepcopy(response)
