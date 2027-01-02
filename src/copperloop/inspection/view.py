"""Small public PCB views built from the actual saved layout, independent of the solver."""

import re
from collections import defaultdict
from hashlib import sha256

from ..board import child, children, read_board

MAX_ACTIONS = 12
MAX_SUBMISSIONS = 2
MODES = ("named", "aliased")
POLICIES = ("replay", "local", "inspect", "repair")
PROTOCOL = "copperloop-inspection-1"


def _opaque(salt, name):
    return sha256(f"{PROTOCOL}/{salt}/{name}".encode()).hexdigest()[:12]


def _type(ref):
    matched = re.fullmatch("([RC])[0-9]+", ref)
    return matched[1] if matched else "device"


class View:
    def __init__(self, root, brief, mode, salt):
        if mode not in MODES:
            raise ValueError("Unknown reference view")
        self.mode = mode
        self.public = brief
        terminals = {p["reference"] for p in brief["ports"]}
        sources = {p["driven_net"] for p in brief["ports"]} | {"GND"}
        self.names = {}
        self.parts = {}
        self.nets = defaultdict(list)
        for fp in children(root, "footprint"):
            attrs = {p[1]: p[2] for p in children(fp, "property")}
            ref = attrs.get("Reference")
            if not ref:
                continue
            kind = _type(ref)
            display = ref
            if mode == "aliased" and ref not in terminals:
                display = kind[0].upper() + _opaque(salt, "reference/" + ref)
            if display in self.names:
                raise ValueError("Non-unique board reference")
            self.names[display] = ref
            pads = {}
            for pad in children(fp, "pad"):
                pin = pad[1]
                if not pin or not children(pad, "net"):
                    continue
                net = child(pad, "net")[-1]
                if not net:
                    continue
                if mode == "aliased" and net not in sources:
                    net = "N" + _opaque(salt, "net/" + net)
                if pin in pads:
                    if pads[pin] != net:
                        raise ValueError("One pad number belongs to two nets")
                    continue
                pads[pin] = net
                self.nets[net].append(dict(reference=display, pin=pin, kind=kind))
            self.parts[display] = dict(
                reference=display,
                kind=kind,
                value=attrs.get("Value", "") if kind in ("R", "C") else None,
                pins=[dict(pin=pin, net=net) for pin, net in sorted(pads.items())],
            )
        for items in self.nets.values():
            items.sort(key=lambda p: (p["reference"], p["pin"]))

    @classmethod
    def from_board(cls, board, bench, mode):
        return cls(read_board(board), bench.public(), mode, bench.source["digest"])

    def connections(self, reference, pin, offset=0):
        part = self.parts.get(reference)
        if part is None:
            return {"error": "unknown_reference"}
        net = next((p["net"] for p in part["pins"] if p["pin"] == pin), None)
        if net is None:
            return {"error": "unknown_pin"}
        rows = self.nets[net]
        page = _page(rows, offset, "terminals")
        return page if "error" in page else dict(net=net, **page)

    def component(self, reference, offset=0):
        part = self.parts.get(reference)
        if part is None:
            return {"error": "unknown_reference"}
        page = _page(part["pins"], offset, "pins")
        if "error" in page:
            return page
        return dict(
            reference=reference,
            kind=part["kind"],
            value=part["value"],
            **page,
        )

    def decode(self, choices):
        if not isinstance(choices, dict) or len(choices) > 16:
            raise ValueError("invalid_map")
        if any(
            k not in self.names or not isinstance(v, str) or len(v) > 16 for k, v in choices.items()
        ):
            raise ValueError("invalid_reference_or_label")
        return {self.names[ref]: value for ref, value in choices.items()}


def _page(rows, offset, name):
    if type(offset) is not int or offset < 0 or offset > len(rows):
        return dict(error="invalid_offset")
    return {
        name: rows[offset : offset + 16],
        "next": offset + 16 if len(rows) > offset + 16 else None,
    }
