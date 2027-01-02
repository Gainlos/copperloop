"""Deterministic development controls. Search a limited grammar of passive ladders."""

from itertools import islice, product

import numpy as np

from .contract import BLANK, LOCATIONS, PITCH, VALUES, procurement, validate
from .network import electrical, graph_key, margins, problems

ARMS = ("blank", "link", "divider", "joint", "alternate")
# A string denotes a series part followed by zero or more parallel branches to ground.
# The verifier accepts arbitrary legal graphs, including those outside this grammar.
FAMILIES = (
    (("R",), ("C",)),
    (("RR",), ("RC",), ("CR",), ("CC",)),
    (("RRC",), ("RC", "R"), ("CR", "R"), ("R", "CR"), ("R", "RC"), ("R", "RR")),
    (("RC", "RC"),),
)
BATCH = 256


def _layout(pattern):
    series = len(pattern)
    count = sum(map(len, pattern))
    x, y, _ = LOCATIONS["J1"]
    finish = LOCATIONS["J2"][0]
    gap = (finish - x - series * PITCH) / (count + 1)
    nets = {}
    location = {}
    lines = []
    shunts = [x]
    last = x
    source = "VIN"

    def track(net, a, b, row):
        lines.append(dict(net=net, layer="F.Cu", points=[[a, row], [b, row]]))

    for stage, group in enumerate(pattern):
        dest = "OUT" if stage == series - 1 else ("A", "B")[stage]
        for j, kind in enumerate(group):
            ref = kind + str(1 + sum(r.startswith(kind) for r in nets))
            at = x + round((len(nets) + 1) * gap) + (stage + int(j != 0)) * PITCH
            track(source, last, at, y)
            if j == 0:
                location[ref] = [at, y, "H"]
                nets[ref] = [source, dest]
                last = at + PITCH
                source = dest
            else:
                location[ref] = [at, y, "V"]
                nets[ref] = [dest, "GND"]
                shunts.append(at)
                last = at
    track("OUT", last, finish, y)
    shunts.append(finish)
    for a, b in zip(shunts, shunts[1:], strict=False):
        track("GND", a, b, y + PITCH)
    return dict(netlist=nets, place=location, tracks=lines)


def _rank(brief, layout, choices, counts):
    preferred = None
    it = iter(choices)
    while offers := list(islice(it, BATCH)):
        counts["generated"] += len(offers)
        usable = []
        for offer in offers:
            purchase = procurement(offer)
            if purchase["within_budget"] and not purchase["shortage"]:
                usable.append(offer)
        if not usable:
            continue
        task = electrical(brief, layout["netlist"], usable[0])
        if problems(task):
            continue
        scores = margins(task, usable)
        counts["analyzed"] += len(usable)
        counts["feasible"] += int(np.sum(scores >= 0))
        for i in np.flatnonzero(scores == np.max(scores)):
            candidate = usable[i]
            rank = (
                round(float(scores[i]), 11),
                -procurement(candidate)["unit_cents"],
                tuple(candidate.values()),
            )
            if preferred is None or rank > preferred[0]:
                preferred = rank, dict(layout, bom=candidate), graph_key(task)
    return preferred


def _enumerate(layout):
    refs = list(layout["netlist"])
    for labels in product(*(VALUES[ref[0]] for ref in refs)):
        yield dict(zip(refs, labels, strict=True))


def _extend(brief, winner, counts):
    # Try an additional branch on each stage, allowing all catalogue values for
    # both the new component and one old component at a time.
    _, design, _ = winner
    stages = []
    for ref, (_, b) in design["netlist"].items():
        if b != "GND":
            stages.append([])
        stages[-1].append(ref)
    for i in range(len(stages)):
        for kind in VALUES:
            groups = [list(stage) for stage in stages]
            groups[i].append(kind)
            pattern = tuple("".join(r[0] for r in group) for group in groups)
            layout = _layout(pattern)
            refs = list(layout["netlist"])
            source = dict(zip(refs, [r for group in groups for r in group], strict=True))
            new = next(r for r, old in source.items() if old == kind)
            start = {r: design["bom"][old] for r, old in source.items() if r != new}
            choices = (
                start | {new: a, r: b} for r in start for a in VALUES[kind] for b in VALUES[r[0]]
            )
            proposal = _rank(brief, layout, choices, counts)
            if proposal and proposal[0][0] >= 0:
                return proposal
    return None


def solve(brief):
    """Find the first feasible size, then seek a non-isomorphic second witness."""
    counts = dict(generated=0, analyzed=0, feasible=0)
    candidates = []
    by_size = []
    link = dict(_layout(("R",)), bom={"R1": "10k"})
    divider = None
    for group in FAMILIES:
        for pattern in group:
            layout = _layout(pattern)
            pick = _rank(brief, layout, _enumerate(layout), counts)
            if not pick:
                continue
            if pattern == ("RR",):
                divider = pick[1]
            if pick[0][0] >= 0:
                candidates.append(pick)
        by_size.append(counts.copy())
        if divider and len({row[2] for row in candidates}) >= 2:
            break
    if not candidates or not divider:
        raise ValueError("Search found no feasible primary circuit")
    candidates.sort(key=lambda row: (-len(row[1]["bom"]), row[0]), reverse=True)
    best = candidates[0]
    other = next((row for row in candidates if row[2] != best[2]), None)
    if other is None:
        other = _extend(brief, best, counts)
    if other is None:
        raise ValueError("Search found no feasible alternative circuit")
    controls = {
        "blank": BLANK,
        "link": link,
        "divider": divider,
        "joint": best[1],
        "alternate": other[1],
    }
    return {k: validate(v) for k, v in controls.items()}, dict(**counts, cumulative=by_size)
