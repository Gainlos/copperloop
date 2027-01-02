"""Nine-key, three-row digital matrix with at most two series diodes.

slots[key] = 3 * row + column. A positive diode conducts from column
(anode) to row. A zero denotes a bare switch. Each readout is a nine-bit
string in row-major order with low = "0". Unselected rows float.
"""

from collections import Counter
from itertools import combinations
from math import comb, factorial

_KEYS = range(9)
_PAIRS = tuple(combinations(range(4), 2)) + tuple(combinations(range(4, 9), 2))
_SHORT = ((),) + tuple(combinations(_KEYS, 1)) + tuple(combinations(_KEYS, 2))


def pairs():
    """All 16 same-group modifier pairs, in lexicographic order."""
    return list(_PAIRS)


def _check_pair(pair):
    if type(pair) is not tuple or any(type(k) is not int for k in pair) or pair not in _PAIRS:
        raise ValueError("expected a sorted same-group pair from pairs()")


def _check_board(slots, diodes):
    if (
        type(slots) is not list
        or len(slots) != 9
        or any(type(s) is not int for s in slots)
        or sorted(slots) != list(_KEYS)
    ):
        raise ValueError("slots must be a permutation of 0..8")
    if (
        type(diodes) is not list
        or len(diodes) != 9
        or any(type(d) is not int or d not in (-1, 0, 1) for d in diodes)
        or sum(map(abs, diodes)) > 2
    ):
        raise ValueError("expected nine directions in {-1, 0, 1}, at most two nonzero")


def _actions(pair):
    return [*_SHORT, *(tuple(sorted((*pair, k))) for k in _KEYS if k not in pair)]


def actions(pair):
    """Idle, all singles, all doubles, and the seven allowed triples."""
    _check_pair(pair)
    return _actions(pair)


def _read(slots, diodes, keys):
    # Reverse the conducting edges and flood from each grounded row. A reached
    # column has a conducting path into that row in the original graph.
    reverse = [[] for _ in range(6)]
    for key in keys:
        row, column = divmod(slots[key], 3)
        column += 3
        if diodes[key] >= 0:
            reverse[row].append(column)
        if diodes[key] <= 0:
            reverse[column].append(row)
    bits = []
    for row in range(3):
        low = {row}
        pending = [row]
        while pending:
            for node in reverse[pending.pop()]:
                if node not in low:
                    low.add(node)
                    pending.append(node)
        bits.extend("0" if col in low else "1" for col in range(3, 6))
    return "".join(bits)


def signature(slots, diodes, keys):
    """Read a switch state without using the expected action or the key table."""
    _check_board(slots, diodes)
    if (
        type(keys) not in (list, tuple, set, frozenset)
        or any(type(k) is not int or k not in _KEYS for k in keys)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("expected distinct keys from 0..8")
    return _read(slots, diodes, keys)


def evaluate(slots, diodes, pair):
    """Check injectivity. A failed check still includes every allowed reading."""
    _check_board(slots, diodes)
    first = {}
    collision = None
    readings = []
    for keys in actions(pair):
        value = _read(slots, diodes, keys)
        readings.append(dict(keys=list(keys), signature=value))
        if collision is None and value in first:
            collision = dict(first=list(first[value]), second=list(keys), signature=value)
        first.setdefault(value, keys)
    return dict(ok=collision is None, counterexample=collision, readings=readings)


def strong(pair):
    """Use fixed wiring and break one of the two competing three-edge paths.

    With at most three keys down, a phantom low comes from a rectangle with
    three closed corners. Its middle switch must conduct from row to column.
    For adjacent modifiers the competing middle switches are the modifiers.
    For diagonal modifiers they are the other two corners. Block one and no
    *two allowed* triples can generate the same complete rectangle.
    """
    _check_pair(pair)
    a, b = pair
    r, c = divmod(a, 3)
    s, d = divmod(b, 3)
    protected = a if r == s or c == d else 3 * r + d
    diodes = [0] * 9
    diodes[protected] = 1
    return list(_KEYS), diodes


def _passing_physical_pairs(sites):
    # Key labels here are temporarily the physical slots. The same 130 switch
    # states suffice for every possible relabeling and every task.
    directions = [int(k in sites) for k in _KEYS]
    states = (*_SHORT, *combinations(_KEYS, 3))
    lookup = {keys: _read(_KEYS, directions, keys) for keys in states}
    passing = []
    for pair in combinations(_KEYS, 2):
        allowed = _actions(pair)
        if len({lookup[keys] for keys in allowed}) == len(allowed):
            passing.append(pair)
    return passing


def fixed_bound():
    """Exact fixed-hardware coverage even with a separate arbitrary decoder per task.

    Reverse orientations lose immediately on idle versus one closed switch.
    Row and column permutations only permute the bits. Positive diode sites
    therefore have five shapes: none, one, row pair, column pair, diagonal.
    For a shape, the subset of slots holding keys 0..3 determines which of
    the 36 physical pairs belong to the 16 tasks. Permutations within each
    group preserve the total, so only 5 * C(9,4) groupings need evaluation.
    """
    shapes = (((), 1), ((0,), 9), ((0, 1), 9), ((0, 3), 9), ((0, 4), 18))
    reverse_count = factorial(9) * (9 + 3 * comb(9, 2))
    histogram = Counter({0: reverse_count})
    classes = []
    best = -1
    for sites, multiplicity in shapes:
        passing = _passing_physical_pairs(sites)
        grouped = Counter()
        for first_group in combinations(_KEYS, 4):
            count = sum((a in first_group) == (b in first_group) for a, b in passing)
            grouped[count] += 1
            if count > best:
                best = count
                slots = [*first_group, *(k for k in _KEYS if k not in first_group)]
                diodes = [int(s in sites) for s in slots]
        classes.append(
            dict(
                sites=list(sites),
                multiplicity=multiplicity,
                maximum=max(grouped),
                histogram={str(k): grouped[k] for k in sorted(grouped)},
            )
        )
        for k, n in grouped.items():
            histogram[k] += n * multiplicity * factorial(4) * factorial(5)

    witness = dict(slots=slots, diodes=diodes, passed=[], failed=[])
    for pair in pairs():
        result = evaluate(slots, diodes, pair)
        witness["passed" if result["ok"] else "failed"].append(list(pair))
    if len(witness["passed"]) != best:
        raise ArithmeticError("witness does not reproduce the quotient count")
    return dict(
        maximum=best,
        tasks=len(_PAIRS),
        hardware=sum(histogram.values()),
        reversed=reverse_count,
        classes=classes,
        histogram={str(k): histogram[k] for k in sorted(histogram)},
        witness=witness,
    )


if __name__ == "__main__":
    import json

    print(json.dumps(fixed_bound(), indent=2))
