"""Only agent-visible tools. Submitting a proposal never runs or approves the final evaluator."""

from copy import deepcopy

from ..chord import study
from ..transferlab.contract import need
from . import interface as api

ARMS = ("boolean", "counterexample", "joint")


def ints(n, lo, hi):
    return dict(
        type="array", minItems=n, maxItems=n, items=dict(type="integer", minimum=lo, maximum=hi)
    )


def schema(properties, optional=()):
    return dict(
        type="object",
        properties=properties,
        required=[k for k in properties if k not in optional],
        additionalProperties=False,
    )


DESIGN = dict(slots=ints(9, 0, 8), diodes=ints(9, -1, 1))
SCHEMAS = dict(
    brief=schema({}),
    probe=schema(DESIGN),
    route=schema(dict(DESIGN, table=ints(512, 0, 65535)), ("table",)),
    submit=schema(
        dict(ticket=dict(type="string", pattern="^[0-9a-f]{64}$", minLength=64, maxLength=64))
    ),
)


class Workshop:
    def __init__(self, groups, arm="counterexample"):
        need(arm in ARMS, "mode")
        self.groups = deepcopy(groups)
        self.arm = arm
        self.public = dict(api.brief(groups), solver="joint" if arm == "joint" else "individual")
        self.started = False
        self.probes = 0
        self.routes = 0
        self.copies = {}
        self.selected = None
        self.ledger = []

    def ask(self, name, args):
        need(
            type(name) is str and name in SCHEMAS and type(args) is dict and self.selected is None,
            "tool_state",
        )
        spec = SCHEMAS[name]
        need(set(spec["required"]) <= args.keys() <= spec["properties"].keys(), "tool_arguments")
        if name == "brief":
            need(not self.started, "brief_once")
            self.started = True
            return deepcopy(self.public)
        need(self.started, "brief_required")
        if name == "probe":
            need(self.probes < api.PROBES, "probe_budget")
            self.probes += 1
            result = api.preview(self.groups, args["slots"], args["diodes"])
            if self.arm == "boolean":
                result = {"ok": result["ok"]}
        elif name == "route":
            need(self.routes < api.ROUTES, "route_budget")
            self.routes += 1
            files = api.make(self.groups, args)
            ready = api.describe(self.groups, files)
            ticket = study.pin(dict(groups=self.groups, project=ready["sha256"]))
            self.copies[ticket] = files
            result = dict(
                ticket=ticket,
                cost=ready["cost"],
                generated_decoder="table" not in args,
                files=len(files),
            )
        else:
            ticket = args["ticket"]
            need(type(ticket) is str and ticket in self.copies, "unknown_ticket")
            self.selected = ticket
            result = dict(ticket=ticket, submitted=True)
        self.ledger.append(dict(tool=name, arguments=study.pin(args), result=deepcopy(result)))
        return result

    def submitted(self):
        need(self.selected is not None, "no_submission")
        return self.copies[self.selected].copy()
