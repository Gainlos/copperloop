"""Reproduce every permitted open witness around one fixed, broken route per job."""

from math import dist

from ..blind.workorder import canonical, digest
from ..board import child, children
from .board import place
from .contract import JOBS, need, uid


def item(segment):
    a, b = segment["start"], segment["end"]
    text = f"Track [{segment['net']}] on {segment['layer']}, length {dist(a, b):.4f} mm"
    return dict(description=text, pos=dict(x=float(a[0]), y=float(a[1])), uuid=segment["uuid"])


def pads(pcb, signal, point):
    """Only bare SMD contacts whose centres coincide with the chosen vertex."""
    for fp in children(pcb, "footprint"):
        pos = child(fp, "at")[1:]
        ref = next(r[2] for r in children(fp, "property") if r[1] == "Reference")
        for pad in children(fp, "pad"):
            if str(pad[2]) != "smd" or not any(n[1] == signal for n in children(pad, "net")):
                continue
            origin = [*pos[:2], pos[2] % 360 if len(pos) > 2 else 0]
            xy = place(origin, *child(pad, "at")[1:3])
            if xy == point:
                yield dict(
                    ref=ref,
                    pin=str(pad[1]),
                    net=signal,
                    layer=child(fp, "layer")[1],
                    point=xy,
                    uuid=child(pad, "uuid")[1],
                )


def pad_item(pad, net, anchor):
    need(pad["point"] == anchor and pad["net"] == net, "pad_contact")
    return dict(
        description=f"Pad {pad['pin']} [{net}] of {pad['ref']} on {pad['layer']}",
        pos=dict(x=float(anchor[0]), y=float(anchor[1])),
        uuid=pad["uuid"],
    )


def extract(job, pcb, erc, drc, sha):
    """Generate this compact development fixture from one native negative control."""
    signal = JOBS[job][0]
    segments = []
    for row in children(pcb, "segment"):
        if child(row, "net")[1] != signal:
            continue
        segments.append(
            dict(
                net=signal,
                layer=child(row, "layer")[1],
                start=child(row, "start")[1:],
                end=child(row, "end")[1:],
                uuid=child(row, "uuid")[1],
            )
        )
    escape = next(s for s in segments if s["uuid"] == uid("segment", 0, 0))
    old = [s for s in segments if s["uuid"] not in {uid("segment", 0, n) for n in range(7)}]
    vertices = {tuple(s[k]) for s in old for k in ("start", "end")}
    pairs = sorted((dist(v, escape[k]), v, k) for v in vertices for k in ("start", "end"))
    need(len(pairs) >= 2 and pairs[0][0] < pairs[1][0], "nonunique_anchor")
    gap, point, side = pairs[0]
    contacts = [s for s in old if list(point) in (s["start"], s["end"])]
    fixed = dict(
        erc=[v for sheet in erc["sheets"] for v in sheet["violations"]],
        drc=drc["violations"],
        parity=drc["schematic_parity"],
    )
    return dict(
        saved=sha,
        anchor=list(point),
        escape=escape,
        side=side,
        gap=gap,
        old_pads=list(pads(pcb, signal, list(point))),
        new_pads=list(pads(pcb, signal, escape[side])),
        originals=sorted(contacts, key=lambda s: s["uuid"]),
        fixed={k: sorted(digest(canonical(v)) for v in rows) for k, rows in fixed.items()},
    )


def alternatives(job, record):
    """Do not ignore UUIDs. Commit all non-open diagnostics and both exact items."""
    signal = JOBS[job][0]
    old, escape = record["originals"], record["escape"]
    anchor = record["anchor"]
    need(
        escape["uuid"] == uid("segment", 0, 0)
        and escape["layer"] == "B.Cu"
        and escape["net"] == signal
        and record["side"] in ("start", "end")
        and record["gap"] == dist(anchor, escape[record["side"]])
        and set(record["fixed"]) == {"drc", "erc", "parity"}
        and 1 <= len(old) <= 2,
        "escape_geometry",
    )
    choices = {}
    start = [pad_item(pad, signal, anchor) for pad in record["old_pads"]]
    end = [
        item(escape),
        *[pad_item(pad, signal, escape[record["side"]]) for pad in record["new_pads"]],
    ]
    for line in old:
        need(
            line["net"] == signal
            and line["uuid"] != escape["uuid"]
            and anchor in (line["start"], line["end"]),
            "contact_geometry",
        )
        start.append(item(line))
    from itertools import product

    for source, target in product(start, end):
        for a, b in ((source, target), (target, source)):
            violation = dict(
                description="Missing connection between items",
                severity="error",
                type="unconnected_items",
                items=[a, b],
            )
            encoded = canonical(dict(record["fixed"], opens=[digest(canonical(violation))]))
            choices[digest(encoded)] = [a["uuid"], b["uuid"]]
    need(len(choices) == 2 * len(start) * len(end), "ambiguous_escape")
    return choices
