"""Host-only order, challenge measurement and evidence gate."""

from copy import deepcopy
from functools import lru_cache

from ..blindprobe.instrument import schema
from ..netwindow import analytic
from ..probework.instrument import POINT
from ..transferlab.contract import need
from . import inventory as inv

PORTS = dict(
    type="array",
    minItems=3,
    maxItems=3,
    items=dict(type="string", enum=["V5", "V12", "LOW", "HIGH", "GND"]),
)
PARTS = dict(
    type="array", minItems=3, maxItems=3, items=dict(type="integer", minimum=1, maximum=82000)
)
SCHEMAS = {
    "order": schema(),
    "measure": schema(topology=PORTS, design=PARTS, point=POINT),
    "submit": schema(topology=PORTS, design=PARTS),
    "review": schema(review={"type": "boolean"}),
}
CENTER = (0,) * 9


@lru_cache(maxsize=32768)
def measure(top, design, point):
    return tuple(analytic.sample(design, *top, point))


def parse(spec, args):
    top, parts = args["topology"], args["design"]
    need(type(top) is list and type(parts) is list, "lists")
    inv.nodes.validate(parts, top)
    need(all(v in domain for v, domain in zip(parts, spec["stock"], strict=True)), "unavailable")
    return tuple(top), tuple(parts)


class Service:
    def __init__(self, index):
        self.spec = inv.spec(index)
        self.ledger = []
        self.seen = {}
        self.decision = None

    def ask(self, name, args):
        need(
            self.decision is None
            and name in SCHEMAS
            and type(args) is dict
            and args.keys() == SCHEMAS[name]["properties"].keys(),
            "request",
        )
        need((not self.ledger) == (name == "order"), "sequence")
        if name == "order":
            response = self.spec
        elif name == "review":
            need(args["review"] is True and self.seen, "review")
            response = self.decision = deepcopy(args)
        else:
            choice = parse(self.spec, args)
            if name == "measure":
                p = args["point"]
                need(
                    type(p) is list
                    and len(p) == 9
                    and all(type(x) is int and x in (-1, 0, 1) for x in p),
                    "point",
                )
                key = choice, tuple(p)
                need(key not in self.seen and len(self.seen) < inv.BUDGET, "budget")
                need(key[1] == CENTER or (choice, CENTER) in self.seen, "nominal")
                self.seen[key] = measure(*choice, key[1])
                response = dict(margins=list(self.seen[key]))
            else:
                need(
                    (choice, CENTER) in self.seen
                    and all(min(m) >= 0 for (q, _), m in self.seen.items() if q == choice),
                    "evidence",
                )
                response = self.decision = deepcopy(args)
        self.ledger.append(deepcopy(dict(name=name, args=args, reply=response)))
        return deepcopy(response)
