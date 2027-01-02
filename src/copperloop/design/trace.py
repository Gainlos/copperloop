"""Detect repeated length along the same centreline of a saved KiCad layer."""

import math
from collections import defaultdict

NM = 1_000_000


def repeated_mm(segments):
    """Sum multiplicity beyond the first pass, excluding touching and crossing lines."""
    groups = defaultdict(list)
    for _net, layer, ((x, y), (a, b)), _width in segments:
        x, y, a, b = (round(value * NM) for value in (x, y, a, b))
        dx, dy = a - x, b - y
        count = math.gcd(dx, dy)
        if not count:
            raise ValueError("Zero length KiCad track")
        u, v = dx // count, dy // count
        if u < 0 or (u == 0 and v < 0):
            u, v = -u, -v
        # Integer normal and tangent projections keep collinearity exact without
        # introducing a tolerance at T-junctions, splits or diagonal contacts.
        offset = u * y - v * x
        low, high = sorted((u * x + v * y, u * a + v * b))
        groups[layer, u, v, offset].append((low, high))
    excess = 0
    for (_, u, v, _), intervals in groups.items():
        end = None
        total = 0
        for a, b in sorted(intervals):
            if end is not None and a < end:
                total += min(b, end) - a
            end = b if end is None else max(end, b)
        excess += total / math.hypot(u, v)
    return round(excess / NM, 6)
