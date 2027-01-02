"""Anonymous component and pin-group graph comparisons, with no I/O.

Four alternating rounds of colour refinement capture whole-graph similarity.
Terminal-aware neighbourhoods support a separate local-copy screen. Neither
is an isomorphism proof or evidence that two sources are independent.
"""

import json
import re
from collections import defaultdict
from hashlib import sha256
from typing import NamedTuple


class Graph(NamedTuple):
    labels: tuple  # (role, normalized intrinsic value). List index is transient.
    groups: tuple  # connected pin groups, never a name or network code


def role(part, value, pins):
    p = part.upper()
    v = re.sub(r"\s+", "", value.lower()).replace("µ", "u").replace("μ", "u").replace("ω", "r")
    if {"A5", "B5"}.issubset(pins):
        return "port", "usb"
    if p in ("R", "R_SMALL", "R_US") or (
        len(pins) == 2 and re.fullmatch(r"\d+(?:\.\d+)?[krm](?:\d+%?)?", v)
    ):
        return "resistor", v.split("/")[0]
    if p in ("C", "C_SMALL", "C_POLARIZED") or re.match(r"^\d+(?:\.\d+)?[pnum]f?(?:/|$)", v):
        return "capacitor", v.split("/")[0].removesuffix("f")
    if p.startswith(("CONN", "TESTPOINT", "PINHEADER", "TERMINAL", "USB", "TYPE-C")):
        return "port", "generic"
    if p.startswith(("SW_", "JUMPER", "FUSE", "SOLDERJUMPER")):
        return "switch", "generic"
    if len(pins) >= 3 and re.search("[a-z]", v) and re.search("[0-9]", v):
        return "chip", v
    if p.startswith(("D", "LED")):
        return "diode", v
    return "other", v


def anonymous(inputs, randomize=None):
    parts, symbol, wires, pins = inputs
    # Deliberately replace all reference strings before resolving the joins.
    refs = sorted(parts)
    lines = sorted(wires)
    if randomize:
        randomize.shuffle(refs)
        randomize.shuffle(lines)
    names = {ref: f"anonymous_{i}" for i, ref in enumerate(refs)}
    index = {names[r]: i for i, r in enumerate(refs)}
    labels = tuple(role(symbol[r], parts[r][1], pins[r]) for r in refs)
    groups = []
    for line in lines:
        bag = [(index[names[r]], pin) for r, pin in line]
        if randomize:
            randomize.shuffle(bag)
        groups.append(tuple(bag))
    return Graph(labels, tuple(groups))


def root_pin(g, i, p):
    # Only resistor terminal numbering is treated as interchangeable.
    return "*" if g.labels[i][0] == "resistor" else p


def mark(obj):
    return sha256(json.dumps(obj, separators=(",", ":")).encode()).hexdigest()


def refinement(g):
    # 4 alternating rounds of terminal-aware colour refinement on the full graph.
    colors = [mark(label) for label in g.labels]
    for _ in range(4):
        incoming = [[] for _ in colors]
        net_colors = []
        for group in g.groups:
            color = mark(sorted((colors[i], root_pin(g, i, p)) for i, p in group))
            net_colors.append(color)
            for i, p in group:
                incoming[i].append((root_pin(g, i, p), color))
        colors = [mark((old, sorted(items))) for old, items in zip(colors, incoming, strict=True)]
    return mark([sorted(colors), sorted(net_colors)])


def adjacency(g):
    linked = [defaultdict(set) for _ in g.labels]
    for group in g.groups:
        if len(group) > 7:
            continue  # suppress high fanout, independent of ground or supply names
        for i, p in group:
            for j, q in group:
                if i != j:
                    linked[i][j].add((root_pin(g, i, p), root_pin(g, j, q)))
    return linked


def usb(g, links):
    # Do not promote a common pair of Type-C sink pulldowns to provenance.
    for i, label in enumerate(g.labels):
        if label == ("port", "usb"):
            points = {
                p
                for j in links[i]
                for p, _ in links[i][j]
                if g.labels[j] in {("resistor", "5.1k"), ("resistor", "5k1")}
            }
            if {"A5", "B5"}.issubset(points):
                return True
    return False


def paired(a, b, la, lb, i, j):
    # Match direct neighbours injectively on the same chip pins and remote
    # terminals. Identical repeated neighbours may not inflate the count.
    def inventory(g, links, r):
        groups = defaultdict(list)
        for peer, pins in links[r].items():
            groups[(g.labels[peer], tuple(sorted(pins)))].append(peer)
        return groups

    left = inventory(a, la, i)
    right = inventory(b, lb, j)
    keys = set(left) & set(right)
    count = sum(min(len(left[k]), len(right[k])) for k in keys)
    pin_count = len({p for _, pairs in keys for p, q in pairs})
    labels = {value for value, _ in keys}
    specific = {
        v
        for v in labels
        if v[0] not in {"port", "switch"}
        and v[1] not in {"", "generic", "led", "10k", "5.1k", "100n", "1u"}
    }

    def onward(g, links, center, peers):
        paths = set()
        for x in peers:
            for y, edges in links[x].items():
                if y != center and y not in links[center]:
                    for u, v in edges:
                        paths.add((u, v, g.labels[y]))
        return paths

    # Second-hop corroboration requires unique first-hop endpoints on both sides.
    depth = sum(
        bool(onward(a, la, i, left[k]) & onward(b, lb, j, right[k]))
        for k in keys
        if len(left[k]) == len(right[k]) == 1
    )
    return dict(
        shared_peers=count,
        shared_pins=pin_count,
        distinct_tags=len(labels),
        specific=len(specific),
        corroborated=depth,
        smaller_degree=min(len(la[i]), len(lb[j])),
    )


def _check(g):
    if not g.labels or any(
        len(label) != 2 or any(type(s) is not str for s in label) for label in g.labels
    ):
        raise ValueError("invalid_component_tag")
    used = set()
    for net in g.groups:
        if len(net) < 2:
            raise ValueError("empty_connection")
        for i, pin in net:
            if (
                type(i) is not int
                or not 0 <= i < len(g.labels)
                or type(pin) is not str
                or not pin
                or (i, pin) in used
            ):
                raise ValueError("invalid_terminal")
            used.add((i, pin))


def classify(same_refinement, usb_pattern, local):
    """Replay both screens from anonymous counts, without the graph."""
    if (
        type(same_refinement) is not bool
        or type(usb_pattern) is not bool
        or type(local) is not list
    ):
        raise ValueError("invalid_record")
    roots = []
    first_screen = False
    for evidence in local:
        if type(evidence) is not dict or set(evidence) != {
            "shared_peers",
            "shared_pins",
            "distinct_tags",
            "specific",
            "corroborated",
            "smaller_degree",
            "usb_only",
        }:
            raise ValueError("invalid_evidence")
        blocked = evidence["usb_only"]
        if (
            type(blocked) is not bool
            or (blocked and not usb_pattern)
            or any(type(v) is not int or v < 0 for k, v in evidence.items() if k != "usb_only")
        ):
            raise ValueError("invalid_evidence_counts")
        peers = evidence["shared_peers"]
        pins = evidence["shared_pins"]
        labels = evidence["distinct_tags"]
        specific = evidence["specific"]
        depth = evidence["corroborated"]
        denominator = evidence["smaller_degree"]
        if (
            not specific <= labels <= peers <= denominator
            or depth > peers
            or bool(pins) != bool(peers)
            or bool(labels) != bool(peers)
        ):
            raise ValueError("inconsistent_neighbourhood")
        ratio = peers / max(1, denominator)
        initial = (
            not blocked
            and pins >= 3
            and peers >= 4
            and labels >= 3
            and ratio >= 0.5
            and (specific >= 2 or depth >= 2)
        )
        first_screen |= initial
        # Tuned after single-ring reference circuits triggered the initial screen.
        roots.append(
            dict(
                shared_peers=peers,
                shared_pins=pins,
                distinct_tags=labels,
                specific=specific,
                corroborated=depth,
                containment=round(ratio, 4),
                strong=initial and depth > 0,
                usb_only=blocked,
            )
        )
    best = max(
        roots,
        key=lambda x: tuple(
            x[k]
            for k in (
                "strong",
                "shared_pins",
                "shared_peers",
                "distinct_tags",
                "specific",
                "corroborated",
                "containment",
                "usb_only",
            )
        ),
        default=None,
    )
    if best and best["strong"]:
        decision = "possible_lineage"
    elif usb_pattern or same_refinement or (best and best["shared_pins"] >= 2):
        decision = "review"
    else:
        decision = "insufficient_signal"
    return dict(
        decision=decision,
        initial_possible=first_screen,
        same_refinement=same_refinement,
        usb_pattern=usb_pattern,
        best=best,
    )


def compare(a, b):
    """Return full-graph and local signals, with anonymous review evidence only."""
    _check(a)
    _check(b)
    la, lb = adjacency(a), adjacency(b)
    common = usb(a, la) and usb(b, lb)

    def commodity(g, links):
        return {
            neighbor
            for root, value in enumerate(g.labels)
            if value == ("port", "usb")
            for neighbor in links[root]
        }

    oa, ob = commodity(a, la), commodity(b, lb)
    roots = []
    for i, x in enumerate(a.labels):
        if x[0] != "chip":
            continue
        for j, y in enumerate(b.labels):
            if x != y:
                continue
            evidence = paired(a, b, la, lb, i, j)
            evidence["usb_only"] = common and (i in oa or j in ob)
            roots.append(evidence)
    roots.sort(key=lambda item: tuple(item[k] for k in sorted(item)))
    return {**classify(refinement(a) == refinement(b), common, roots), "local": roots}
