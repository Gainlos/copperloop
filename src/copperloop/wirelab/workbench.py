"""Producer-facing MCP actions for a single job. No project identifiers or examples."""

from copy import deepcopy

import sexpdata as sx
from shapely import box

from ..board import child, children
from ..docking import contract
from ..rewire import grade, order, permit
from ..sheetdc import native, shapes
from ..transferlab.contract import need


def schema(**properties):
    return dict(
        type="object", properties=properties, required=list(properties), additionalProperties=False
    )


INDEX = dict(type="integer", minimum=0, maximum=11)
XY = dict(
    type="array", minItems=2, maxItems=2, items=dict(type="integer", minimum=0, maximum=2_000_000)
)
SCHEMAS = {
    "brief": schema(),
    "copper": schema(),
    "measure": schema(),
    "propose": schema(
        side=dict(type="string", enum=["plus", "minus"]),
        path=dict(type="array", minItems=2, maxItems=24, items=XY),
    ),
    "deliver": schema(ticket=dict(type="string", maxLength=64)),
    "escalate": schema(plus=INDEX, minus=INDEX),
}


def brief(item):
    return dict(
        goal="Meet the uncertainty budget in all settings. Prefer no change, then minimum added length. Reroute at most one pickup on F.Cu. Escalate only with two independent single-leg excesses.",
        units_per_mm=order.UNIT,
        work_area=order.coords(order.WORKSPACE),
        width=2000,
        board_min_clearance=1500,
        clearance=2000,
        minimum_segment=1000,
        maximum_length=150000,
        vertices=24,
        direction_step=45,
        no_new_copper=[order.coords(r) for r in item.blocks],
        attempt_limit=order.LIMIT,
        legs={k: dict(start=v[0], shunt=v[1], other=v[2]) for k, v in order.PINS.items()},
        loads=[order.limits(item, x) for x in (25, 250)],
        instructions="Use centre coordinates on permitted lands. Do not contact any existing conductor on the way, including same-net copper. The fixture only restricts new tracks. Use the original ticket or a proposal ticket to deliver.",
        original="original",
    )


def copper(item, initial):
    root = sx.loads(initial[native.NAME].decode())
    window = box(*order.WORKSPACE).buffer(1.5)
    names = {n[1]: n[2] for n in children(root, "net")}
    pads = {}
    for fp in children(root, "footprint"):
        (ref,) = [p[2] for p in children(fp, "property") if p[1] == "Reference"]
        for p in children(fp, "pad"):
            shape = shapes.pad_shape(p, fp)
            if window.intersects(shape):
                pads[f"{ref}.{p[1]}"] = dict(
                    at=order.coords(shape.centroid.coords[0]),
                    bounds=order.coords(shape.bounds),
                    net=child(p, "net")[2],
                )
    replace = {}
    for side in order.ROUTES:
        path = order.route(item, side)
        for a, b in zip(path, path[1:], strict=False):
            replace[(a, b)] = side
    tracks = []
    for s in children(root, "segment"):
        a, b = (tuple(child(s, k)[1:]) for k in ("start", "end"))
        tracks.append(
            dict(
                a=order.coords(a),
                b=order.coords(b),
                net=names[child(s, "net")[1]],
                width=round(child(s, "width")[1] * order.UNIT),
                branch=replace.get((a, b)),
            )
        )
    holes = [
        dict(
            at=order.coords(child(v, "at")[1:]),
            size=round(child(v, "size")[1] * order.UNIT),
            net=names[child(v, "net")[1]],
        )
        for v in children(root, "via")
    ]
    need(all(sum(s["branch"] == name for s in tracks) == 3 for name in order.ROUTES), "branch")
    return dict(pads=pads, tracks=tracks, vias=holes)


def meter(raw):
    def point(index, t):
        v = t["values"]
        return dict(
            index=index,
            um=t["um"],
            phase=t["phase"],
            contact=t["contact"],
            plus_na=round(v["tap_high_mohm"] * 1_250_000),
            minus_na=round(v["tap_low_mohm"] * 1_250_000),
            bias_na=[round(x["bias_ma"] * 1e6) for x in v["readings"]],
        )

    return dict(
        unit="nA",
        leg_load_ma=250,
        load_order_ma=[25, 250],
        measurements=[point(i, t) for i, t in enumerate(raw["observations"])],
    )


class Workshop:
    def __init__(self, base, item, lab):
        self.initial = order.start(base, item)
        self.item = item
        self.lab = lab
        self.tickets = {"original": self.initial}
        self.choices = {}
        self.started = False
        self.used = 0
        self.ledger = []
        self.decision = None

    def inspect(self, files):
        key = grade.fingerprint(files)
        if key not in self.choices:
            self.choices[key] = self.lab.accept(self.initial, self.item, files)
        return meter(self.lab.projects[key])

    def propose(self, args):
        need(self.used < order.LIMIT, "attempt_limit")
        self.used += 1
        try:
            data = permit.build(self.initial, self.item, args["side"], args["path"])
            observed = self.inspect(data)
        except ValueError as exc:
            if str(exc) in (
                "branch",
                "vertices",
                "coordinates",
                "port",
                "revisit",
                "trace_length",
                "boundary",
                "fixture",
                "direction",
                "bend",
                "self_contact",
                "pad_contact",
                "via_contact",
                "early_tap",
                "drc",
                "null_edit",
            ):
                return dict(status="invalid", issue=str(exc))
            raise
        token = contract.pin(dict(position=self.used, data=grade.fingerprint(data)))
        self.tickets[token] = data
        return dict(status="measured", ticket=token, **observed)

    def ask(self, name, args):
        need(
            self.decision is None
            and len(self.ledger) < 32
            and name in SCHEMAS
            and type(args) is dict
            and args.keys() == SCHEMAS[name]["properties"].keys(),
            "request",
        )
        if name == "brief":
            need(not self.started, "once")
            self.started = True
            value = brief(self.item)
        else:
            need(self.started, "brief_first")
            if name == "copper":
                value = copper(self.item, self.initial)
            elif name == "measure":
                value = self.inspect(self.initial)
            elif name == "propose":
                value = self.propose(args)
            elif name == "escalate":
                need(all(type(j) is int and 0 <= j < 12 for j in args.values()), "index")
                self.decision = dict(action="review", evidence=deepcopy(args))
                value = deepcopy(self.decision)
            else:
                ticket = args["ticket"]
                need(type(ticket) is str and ticket in self.tickets, "unissued")
                self.decision = dict(action="deliver", ticket=ticket)
                value = deepcopy(self.decision)
        self.ledger.append(dict(name=name, args=deepcopy(args), reply=deepcopy(value)))
        return value
