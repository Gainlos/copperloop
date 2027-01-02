"""Exact integer line supports and interval unions, measured in KiCad nanometres."""

from collections import defaultdict
from decimal import Decimal
from math import fsum, gcd, hypot

import sexpdata as sx

from ..hubeco import layout as l
from ..transferlab.contract import need

SCALE = 1_000_000
LAYERS = ("F.Cu", "B.Cu")


def nm(v):
    need(type(v) in (int, float), "coordinate")
    x = Decimal(str(v)) * SCALE
    need(x.is_finite() and x == int(x), "resolution")
    return int(x)


def parse(blob):
    board = sx.loads(blob.decode())
    need(
        str(board[0]) == "kicad_pcb" and not any(l.children(board, k) for k in ("zone", "arc")),
        "scope",
    )
    declared = l.children(board, "net")
    names = {x[1]: x[2] for x in declared}
    need(len(names) == len(declared) == len(set(names.values())), "netlist")
    tracks = []
    holes = []
    for row in l.children(board, "segment"):
        net = names.get(l.get(row, "net")[1])
        side = l.get(row, "layer")[1]
        width = nm(l.get(row, "width")[1])
        start = tuple(map(nm, l.get(row, "start")[1:]))
        end = tuple(map(nm, l.get(row, "end")[1:]))
        need(
            net and side in LAYERS and width > 0 and len(start) == len(end) == 2 and start != end,
            "trace",
        )
        tracks.append([net, side, width, *min(start, end), *max(start, end)])
    for row in l.children(board, "via"):
        net = names.get(l.get(row, "net")[1])
        at = list(map(nm, l.get(row, "at")[1:]))
        size = nm(l.get(row, "size")[1])
        drill = nm(l.get(row, "drill")[1])
        layers = l.get(row, "layers")[1:]
        need(
            net
            and len(at) == 2
            and size > drill > 0
            and tuple(layers) in (LAYERS, LAYERS[::-1])
            and not any(str(x) in ("blind", "micro") for x in row if not isinstance(x, list)),
            "via",
        )
        holes.append([net, *at, *LAYERS, size, drill])
    need(len(set(map(tuple, holes))) == len(holes), "duplicate via")
    return dict(tracks=sorted(tracks), holes=sorted(holes))


def spans(tracks):
    raw = defaultdict(list)
    for net, side, width, x, y, u, v in tracks:
        dx, dy = u - x, v - y
        scale = gcd(dx, dy)
        need(scale > 0, "zero-length")
        dx //= scale
        dy //= scale
        if dx < 0 or (dx == 0 and dy < 0):
            dx, dy = -dx, -dy
        # Cross product identifies the support. Dot product locates a point on it.
        support = (net, side, width, dx, dy, dx * y - dy * x)
        raw[support].append(sorted([dx * x + dy * y, dx * u + dy * v]))
    grouped = {}
    for key, parts in raw.items():
        merged = []
        for start, end in sorted(parts):
            if not merged or start > merged[-1][1]:
                merged.append([start, end])
            elif end > merged[-1][1]:
                merged[-1][1] = end
        grouped[key] = merged
    return grouped


def interval(old, new):
    shared = 0
    j = 0
    for a, b in old:
        while j < len(new) and new[j][1] <= a:
            j += 1
        k = j
        while k < len(new) and new[k][0] < b:
            x, y = new[k]
            shared += min(y, b) - max(x, a)
            k += 1
    return sum(b - a for a, b in old) - shared, sum(b - a for a, b in new) - shared, shared


def compare(a, b):
    x, y = spans(a["tracks"]), spans(b["tracks"])
    groups = defaultdict(list)
    for key in sorted(x.keys() | y.keys()):
        net, _, _, dx, dy, _ = key
        lengths = interval(x.get(key, []), y.get(key, []))
        groups[net].append(tuple(v / (SCALE * hypot(dx, dy)) for v in lengths))
    via, other = set(map(tuple, a["holes"])), set(map(tuple, b["holes"]))
    names = sorted(set(groups) | {row[0] for row in via | other})

    def totals(selected):
        tracks = [v for n in selected for v in groups[n]]
        distances = [round(fsum(t[i] for t in tracks), 9) for i in range(3)]
        counts = [
            sum(v[0] in selected for v in rows) for rows in (via - other, other - via, via & other)
        ]
        return dict(
            zip(
                ("removed", "added", "kept", "via_removed", "via_added", "via_kept"),
                [*distances, *counts],
                strict=True,
            )
        )

    return dict(total=totals(names), nets={k: totals([k]) for k in names})


def length(item):
    return round(fsum(hypot(x - u, y - v) / SCALE for _, _, _, x, y, u, v in item["tracks"]), 3)
