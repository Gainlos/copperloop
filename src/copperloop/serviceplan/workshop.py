"""Public MCP actions with no order number or solution hints."""

from copy import deepcopy

from ..servicebench import matrix, policy
from ..transferlab.contract import need


def schema(**properties):
    return dict(
        type="object", properties=properties, required=list(properties), additionalProperties=False
    )


PARTS = dict(
    type="object",
    maxProperties=2,
    properties={ref: dict(type="integer", enum=list(policy.STOCK)) for ref in policy.PADS},
    additionalProperties=False,
)
REVIEW = dict(
    type="array",
    minItems=1,
    maxItems=8,
    uniqueItems=True,
    items=dict(type="string", enum=list(policy.LIMITS)),
)
SCHEMAS = {
    "brief": schema(),
    "measure": schema(),
    "preview": schema(parts=PARTS),
    "deliver": schema(parts=PARTS),
    "escalate": schema(review=REVIEW),
}
LIMIT = 4


def brief(settings):
    return dict(
        goal="Meet all margins with the fewest substitutions. If impossible, escalate with the smallest set of jointly impossible constraints.",
        limits=settings,
        measures=list(policy.LIMITS),
        max_edits=2,
        max_previews=LIMIT,
        inventory=list(policy.STOCK),
        fitted=dict(zip(policy.PADS, policy.FITTED, strict=True)),
        network=dict(
            feed="R30",
            discharge="R31",
            signal=[10000, 10000],
            low=["R34", "R35"],
            high=["R36", "R37"],
        ),
        conditions=dict(
            cap_nf=1200,
            reference_mv=[1223, 1260],
            nominal_mv=1242,
            rail_mv=[4750, 5250],
            short_ohm=1,
            reference_ua=105,
            tolerance_pct=1,
            off_mv=500,
        ),
        units="ohm, mV, uA, us, nF. First five margins in mV, others in uA. Round to six decimals. Zero passes.",
        procedure="Open switch leaves feed to rail, discharge and signal divider to ground. Both thresholds divide reference in top/bottom order. Stress both limits and all resistor endpoints. Shed from high rail at zero leakage. Recover from zero at low rail and max leakage, clamp to zero. Ceiling on high-rail steady idle. Short held on high rail. Active forced at low rail. Subtract guard from each comparison excluding shed. Feed at short to ground. Bleed forced at high rail. Each divider draws at most reference_ua.",
    )


class Workshop:
    def __init__(self, settings):
        self.config = settings
        self.ledger = []
        self.decision = None
        self.probes = 0

    def ask(self, name, args):
        need(self.decision is None and name in SCHEMAS and len(self.ledger) < 32, "terminal")
        need(
            (name == "brief") == (not self.ledger)
            and type(args) is dict
            and set(args) == set(SCHEMAS[name]["properties"]),
            "request",
        )
        if name == "brief":
            result = brief(self.config)
        elif name == "escalate":
            ls = args["review"]
            need(
                type(ls) is list
                and all(type(k) is str and k in policy.LIMITS for k in ls)
                and 1 <= len(ls) == len(set(ls)),
                "review",
            )
            result = self.decision = deepcopy(args)
        else:
            design = policy.apply(args.get("parts", {}))
            if name == "deliver":
                result = self.decision = deepcopy(args)
            else:
                if name == "preview":
                    need(self.probes < LIMIT and args["parts"], "preview budget")
                    self.probes += 1
                row = matrix.outcomes(self.config, [design])[0].tolist()
                result = dict(margins=dict(zip(policy.LIMITS, row, strict=True)))
        self.ledger.append(deepcopy(dict(name=name, args=args, reply=result)))
        return deepcopy(result)
