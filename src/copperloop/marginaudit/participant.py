"""Request sixteen probes without knowing the fixture or endpoint table."""

from ..stresstest.participant import pairs


def measure(origin, width, probe):
    if width not in (5, 7) or len(origin) < width:
        raise ValueError("voltage channels")
    basis = [tuple(int(i == j) for j in range(9)) for i in range(9)]
    rows = [probe(x) for x in basis]
    directions = []
    for j, value in enumerate(origin[:width]):
        delta = [row[j] - value for row in rows]
        estimate = value - sum(map(abs, delta))
        directions.append((estimate, j, tuple(-1 if x >= 0 else 1 for x in delta)))
    points = list(dict.fromkeys([d for _, _, d in sorted(directions)] + pairs(9)))[:7]
    return [*basis, *points], [*rows, *(probe(x) for x in points)]
