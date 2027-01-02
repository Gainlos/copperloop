"""Decode the limited KiCad 10.0.8 CAM profile for generated through-hole boards.

Coordinates and aperture diameters stay in integer nm. No net, object or pin
attribute from the plot contributes to connectivity.
"""

import re
from collections import Counter, defaultdict
from itertools import combinations, pairwise

from shapely import LineString, Point

from ..design import contract
from ..suite.pack import require
from .export import LAYERS

MM = 1_000_000
LAND = 1_800_000
DRILL = 900_000
TRACE = 400_000
PROFILE = 50_000
SIDES = ("F_Cu", "B_Cu")


def segment(a, b, width):
    return (*sorted((a, b)), width)


def parse(name, raw):
    """Accept only dark, absolute, metric circular flashes and straight strokes."""
    function, polarity = LAYERS[name]
    header = [
        "%TF.GenerationSoftware,KiCad,Pcbnew,10.0.8*%",
        "%TF.SameCoordinates,Original*%",
        f"%TF.FileFunction,{function}*%",
        *([f"%TF.FilePolarity,{polarity}*%"] if polarity else []),
        "%FSLAX46Y46*%",
        "%MOMM*%",
        "%LPD*%",
        "G01*",
    ]
    require(
        isinstance(raw, str) and raw.isascii() and len(raw) <= 256000, "Gerber size or encoding"
    )
    lines = []
    for line in raw.splitlines():
        if re.fullmatch(
            r"G04 [^*%]*\*|%(?:TF\.(?:CreationDate|ProjectId)|TA\.AperFunction|TO\.[PNC]),[^%*]*\*%|%TD\*%",
            line,
        ):
            continue
        lines.append(line)
    require(lines[: len(header)] == header and lines[-1:] == ["M02*"], "Unsupported Gerber header")
    apertures = {}
    width = pos = None
    flashes = []
    strokes = []
    for line in lines[len(header) : -1]:
        spec = re.fullmatch(r"%ADD([1-9][0-9]{1,2})C,([0-9])\.([0-9]{6})\*%", line)
        if spec:
            aperture, whole, fractional = spec.groups()
            diameter = int(whole) * MM + int(fractional)
            require(width is None and aperture not in apertures and diameter > 0, "Gerber aperture")
            apertures[aperture] = diameter
            continue
        choice = re.fullmatch(r"D([1-9][0-9]{1,2})\*", line)
        if choice:
            require(choice[1] in apertures, "Undefined aperture")
            width = apertures[choice[1]]
            continue
        draw = re.fullmatch(r"X(-?\d{1,10})Y(-?\d{1,10})D0([123])\*", line)
        require(draw is not None and width is not None, "Unsupported Gerber operation")
        point = int(draw[1]), -int(draw[2])
        if draw[3] == "3":
            flashes.append((point, width))
        elif draw[3] == "1":
            require(pos is not None and pos != point, "Invalid stroke")
            strokes.append(segment(pos, point, width))
        pos = point
    require(len(flashes) <= 64 and len(strokes) <= 512, "Outside profile capacity")
    return flashes, strokes


def xy(point):
    return tuple(
        round((base + step * contract.GRID) * MM)
        for base, step in zip((90, 80), point, strict=True)
    )


def demands(design):
    pins = {}
    for ref, location in (contract.LOCATIONS | design["place"]).items():
        nets = (contract.PORTS | design["netlist"])[ref]
        for i, (p, net) in enumerate(zip(contract.endpoints(*location), nets, strict=True), 1):
            pins[f"{ref}.{i}"] = (xy(p), net)
    return pins


def connectivity(layers, pins):
    """Join touching copper primitives on each side, then join plated lands across layers.

    Called only with the specified, aligned circular land and drill sets. A plated
    through-hole joins its annuli. No same-XY join is inferred for crossing tracks.
    """
    parent = []

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(i, j):
        parent[root(j)] = root(i)

    contacts = {}
    for name in SIDES:
        flashes, strokes = layers[name]
        shapes = []
        for pos, d in flashes:
            idx = len(parent)
            parent.append(idx)
            if pos in contacts:
                join(contacts[pos], idx)
            contacts[pos] = idx
            shapes.append((idx, Point(pos), d))
        for a, b, d in strokes:
            idx = len(parent)
            parent.append(idx)
            shapes.append((idx, LineString([a, b]), d))
        for (i, first, d), (j, second, e) in combinations(shapes, 2):
            if 2 * first.distance(second) <= d + e:
                join(i, j)
    by_net = defaultdict(set)
    islands = defaultdict(list)
    for ref, (point, net) in sorted(pins.items()):
        component = root(contacts[point])
        by_net[net].add(component)
        islands[component].append(ref)
    merged = sorted(
        [
            sorted({pins[k][1] for k in group})
            for group in islands.values()
            if len({pins[k][1] for k in group}) > 1
        ]
    )
    return dict(
        groups=sorted(islands.values()),
        opens=sorted(k for k, v in by_net.items() if len(v) > 1),
        merged=merged,
        floating=len({root(i) for i in parent} - set(islands)),
    )


def inspect(design, drawings):
    require(drawings.keys() == LAYERS.keys(), "Wrong set of fabrication outputs")
    layers = {name: parse(name, drawings[name]) for name in LAYERS}
    pins = demands(design)
    places = [p for p, _ in pins.values()]
    lands = Counter((p, LAND) for p in places)
    drills = Counter((p, DRILL) for p in places)
    w, h = contract.SIZE
    outline = Counter(
        segment(xy(a), xy(b), PROFILE)
        for a, b in pairwise([(0, 0), (w, 0), (w, h), (0, h), (0, 0)])
    )
    gates = dict(
        outline=not layers["Edge_Cuts"][0] and Counter(layers["Edge_Cuts"][1]) == outline,
        lands=len(set(places)) == len(pins) and all(Counter(layers[s][0]) == lands for s in SIDES),
        drill=not layers["PTH-drl"][1] and Counter(layers["PTH-drl"][0]) == drills,
        mask=all(not layers[s][1] and Counter(layers[s][0]) == lands for s in ("F_Mask", "B_Mask")),
    )
    for s in SIDES:
        expected = Counter(
            segment(xy(p), xy(q), TRACE)
            for track in design["tracks"]
            if track["layer"] == s.replace("_", ".")
            for p, q in pairwise(track["points"])
        )
        gates[s] = expected == Counter(layers[s][1])
    graph = connectivity(layers, pins) if gates["lands"] and gates["drill"] else None
    gates["connections"] = (
        (not (graph["opens"] or graph["merged"] or graph["floating"]))
        if graph is not None
        else None
    )
    return dict(
        gates=gates,
        passed=all(gates.values()),
        graph=graph,
        holes=len(layers["PTH-drl"][0]),
        traces=sum(len(layers[s][1]) for s in SIDES),
    )
