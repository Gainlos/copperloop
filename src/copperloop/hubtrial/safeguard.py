"""Supplemental check of numeric nets and full local package geometry."""

import copy

import sexpdata as sx

from ..hubeco.layout import children, get, named, refs
from ..transferlab.contract import need

SOURCES = {
    "U11": "U10",
    "U12": "U9",
    "U13": "U9",
    "J7": "J6",
    "C19": "C17",
    "C20": "C18",
    "C21": "C17",
    "C22": "C17",
    "R27": "R24",
    "R28": "R25",
    "R29": "R26",
    "R30": "R4",
    "R31": "R24",
    "R32": "R26",
    "R33": "R26",
    "R34": "R13",
    "R35": "R26",
    "R36": "R26",
    "R37": "R2",
}
REASSIGNED = {"26": "A2_OK", "43": "A2_EN", "44": "A2_ABOVE", "45": "A2_BELOW"}


def mechanical(f):
    # Elide only identity, absolute XY and electrical labels. Retain every pad,
    # drill, aperture, silk primitive, local orientation, package and courtyard.
    def keep(node, root=False):
        out = []
        for element in node:
            if isinstance(element, list):
                key = str(element[0])
                if key in ("uuid", "net") or (root and key in ("path", "property")):
                    continue
                if root and key == "at":
                    out.append([element[0], *element[3:]])
                else:
                    out.append(keep(element))
            else:
                out.append(element)
        return out

    return sx.dumps(keep(f, True))


def confirm(base, pcb):
    old = refs(base, "footprint")
    current = refs(pcb, "footprint")
    need(
        len(children(pcb, "footprint")) == len(current)
        and current.keys() == old.keys() | SOURCES.keys(),
        "inventory",
    )
    names = {i: v[2] for i, v in named(base, "net").items()}
    for number, name in REASSIGNED.items():
        k = get(named(old["U5"], "pad")[number], "net")[1]
        need(names[k].startswith("unconnected-"), "pin")
        names[k] = name
    actual = {i: v[2] for i, v in named(pcb, "net").items()}
    need(
        len(actual) == len(children(pcb, "net"))
        and all(actual[k] == name for k, name in names.items()),
        "net ID",
    )
    pads = 0
    for target, source in SOURCES.items():
        obj = current[target]
        need(mechanical(obj) == mechanical(old[source]), "package geometry")
        pads += len(children(obj, "pad"))
    return dict(net_ids=len(names), reassigned=len(REASSIGNED), packages=len(SOURCES), pads=pads)


def inspect(raw, changed):
    base = sx.loads(raw.decode())
    pcb = sx.loads(changed.decode())
    result = confirm(base, pcb)
    rejected = []
    for name in ("duplicate", "drill", "paste", "renumber"):
        clone = copy.deepcopy(pcb)
        parts = refs(clone, "footprint")
        pad = named(parts["J7"], "pad")["1"]
        if name == "duplicate":
            parts["J7"].append(copy.deepcopy(pad))
        if name == "drill":
            get(pad, "drill")[1] = 0.8
        if name == "paste":
            get(named(parts["U11"], "pad")["3"], "layers").remove("F.Paste")
        if name == "renumber":
            for net in children(clone, "net") + [
                get(p, "net")
                for f in parts.values()
                for p in children(f, "pad")
                if children(p, "net")
            ]:
                net[1] = {22: 35, 35: 22}.get(net[1], net[1])
        try:
            confirm(base, clone)
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError("missed negative")
    return dict(**result, rejected=rejected)
