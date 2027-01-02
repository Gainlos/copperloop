"""Protocol boundary for a single saved circuit. The grade stays outside."""

from copy import deepcopy
from functools import partial

from ..blindprobe.instrument import schema
from ..servicebench import policy
from ..stresstest import meter
from ..transferlab.contract import need

POINT = dict(
    type="array", minItems=9, maxItems=9, items=dict(type="integer", minimum=-1, maximum=1)
)
FLAGS = dict(
    type="array", maxItems=10, uniqueItems=True, items=dict(type="integer", minimum=0, maximum=9)
)
SCHEMAS = {
    "specification": schema(),
    "measure": schema(point=POINT),
    "conclude": schema(violations=FLAGS),
}


def reader(case):
    family, key, design = case
    if family == "lever":
        return partial(meter.lever, design)
    settings = policy.conditions(policy.SELECTED[key.split(".")[0]])
    return partial(meter.hub, settings, design)


class Service:
    def __init__(self, case):
        self.probe = reader(case)
        self.ledger = []
        self.readings = {}
        self.decision = None

    def ask(self, name, args):
        need(
            self.decision is None
            and name in SCHEMAS
            and type(args) is dict
            and args.keys() == SCHEMAS[name]["properties"].keys(),
            "schema",
        )
        need((name == "specification") == (not self.ledger), "sequence")
        if name == "specification":
            initial = self.probe((0,) * 9)
            self.readings[(0,) * 9] = initial
            response = dict(width=9, nominal=initial, budget=16)
        elif name == "measure":
            x = args["point"]
            need(
                type(x) is list and len(x) == 9 and all(type(i) is int and -1 <= i <= 1 for i in x),
                "point",
            )
            need(len(self.readings) <= 16 and tuple(x) not in self.readings, "query budget")
            self.readings[tuple(x)] = self.probe(tuple(x))
            response = dict(margins=self.readings[tuple(x)])
        else:
            results = args["violations"]
            need(
                len(self.readings) == 17
                and type(results) is list
                and all(type(x) is int for x in results),
                "incomplete",
            )
            actual = [
                i for i, col in enumerate(zip(*self.readings.values(), strict=True)) if min(col) < 0
            ]
            need(results == actual, "unsupported conclusion")
            self.decision = response = deepcopy(args)
        self.ledger.append(deepcopy(dict(name=name, args=args, reply=response)))
        return deepcopy(response)
