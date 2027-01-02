"""Offline impossibility certificates for two specified nine-key work orders.

A scan bit is low iff the column can reach the driven row in a directed
six-node graph. A bare key conducts both ways and a forward diode permits
only column-to-row conduction. Equal signatures for two distinct allowed
actions rule out *every* static decoder for that hardware.

With even one reversed diode, pressing just that key gives only a row-to-
column edge. Like idle, no column can reach any row. All other contacts
are open, so neither their positions nor their polarities can fix this.
"""

from functools import lru_cache
from itertools import combinations, product
from math import factorial

_ORDERS = (
    frozenset(((0, 1), (0, 2), (1, 2), (3, 4), (5, 6))),
    frozenset(((0, 1), (0, 2), (3, 4), (5, 6), (7, 8))),
)
_KEYS = range(9)
_MULTIPLICITY = 2 * factorial(3) ** 2
_COUNT = factorial(9) // _MULTIPLICITY
_FORWARD = tuple(sites for n in range(3) for sites in combinations(_KEYS, n))


def _ensure(valid, code):
    if not valid:
        raise ValueError(code)


def _actions(pairs):
    arrays = (list, tuple, set, frozenset)
    _ensure(type(pairs) in arrays and len(pairs) == 5, "order")
    normalized = set()
    for pair in pairs:
        _ensure(
            type(pair) in arrays
            and len(pair) == 2
            and all(type(k) is int and k in _KEYS for k in pair),
            "order_pair",
        )
        normalized.add(tuple(sorted(pair)))
    _ensure(normalized in _ORDERS, "unsupported_order")
    return {
        triple
        for triple in combinations(_KEYS, 3)
        if any(pair in normalized for pair in combinations(triple, 2))
    }


def _partition(slots):
    """Represent the unordered pair of partitions, with no distinguished key.

    Each block on one axis meets each block on the other in exactly one key.
    Thus choosing the row partition and ordering the two axes' blocks yields
    precisely 2 * 3! * 3! distinct labeled placements. Relabeling lines only
    permutes scan bits. Transposition also reverses every directed edge, so
    each old column-to-row path corresponds to a transposed column-to-row path.
    Both operations preserve equality of signatures for the same actions.
    """
    _ensure(
        type(slots) is list
        and len(slots) == 9
        and all(type(v) is int and v in _KEYS for v in slots)
        and len(set(slots)) == 9,
        "layout",
    )
    rows = [[] for _ in range(3)]
    columns = [[] for _ in range(3)]
    for key, slot in enumerate(slots):
        row, col = divmod(slot, 3)
        rows[row].append(key)
        columns[col].append(key)
    return frozenset((frozenset(map(tuple, rows)), frozenset(map(tuple, columns))))


def _scan(positions, polarities):
    """Compute the nine actual row-major logic levels from directed paths."""
    graph = [[] for _ in range(6)]
    for slot, polarity in zip(positions, polarities, strict=True):
        row, col = divmod(slot, 3)
        col += 3
        if polarity >= 0:
            graph[col].append(row)
        if polarity <= 0:
            graph[row].append(col)
    bits = ["1"] * 9
    for col in range(3):
        reached = {3 + col}
        stack = [3 + col]
        while stack:
            source = stack.pop()
            for target in graph[source]:
                if target not in reached:
                    reached.add(target)
                    stack.append(target)
        for row in range(3):
            if row in reached:
                bits[3 * row + col] = "0"
    return "".join(bits)


@lru_cache(maxsize=504)
def _responses(positions):
    # Only the three closed positions are live. Cache their orientations,
    # not a decision rule or an expected output for a given key set.
    return tuple(_scan(positions, directions) for directions in product((0, 1), repeat=3))


@lru_cache(maxsize=84)
def _polarity_indices(action):
    a, b, c = action
    return tuple(4 * (a in s) + 2 * (b in s) + (c in s) for s in _FORWARD)


def _trace(slots, action):
    states = _responses(tuple(slots[key] for key in action))
    return tuple(states[idx] for idx in _polarity_indices(action))


def _triple(raw, allowed):
    _ensure(type(raw) is list and len(raw) == 3 and all(type(k) is int for k in raw), "action")
    triple = tuple(raw)
    _ensure(triple in allowed, "not_permitted")
    return triple


def _cover(slots, conflicts, allowed):
    _ensure(type(conflicts) is list and 1 <= len(conflicts) <= len(_FORWARD), "conflicts")
    seen = set()
    traces = {}
    covered = [False] * len(_FORWARD)
    for pair in conflicts:
        _ensure(type(pair) is list and len(pair) == 2, "collision_pair")
        left, right = (_triple(a, allowed) for a in pair)
        identity = frozenset((left, right))
        _ensure(left != right and identity not in seen, "duplicate_collision")
        seen.add(identity)
        for action in (left, right):
            if action not in traces:
                traces[action] = _trace(slots, action)
        matched = False
        for i, (x, y) in enumerate(zip(traces[left], traces[right], strict=True)):
            if x == y:
                covered[i] = True
                matched = True
        _ensure(matched, "false_collision")
    _ensure(all(covered), "uncovered_hardware")


def check(pairs, certificate) -> dict:
    """Verify the JSON-decoded placement witnesses without using a solver."""
    allowed = _actions(pairs)
    _ensure(type(certificate) is list and len(certificate) == _COUNT, "placement_count")
    idle = _scan((), ())
    _ensure(all(_scan((site,), (-1,)) == idle for site in _KEYS), "reverse_diode")
    layouts = set()
    witnesses = 0
    for row in certificate:
        _ensure(type(row) is list and len(row) == 2, "placement_record")
        slots, conflicts = row
        identity = _partition(slots)
        _ensure(identity not in layouts, "duplicate_layout")
        layouts.add(identity)
        _cover(slots, conflicts, allowed)
        witnesses += len(conflicts)
    _ensure(len(layouts) * _MULTIPLICITY == factorial(9), "layout_coverage")
    # Among n installed diodes, exactly one of 2**n polarities is all-forward.
    reversed_options = sum(2 ** len(sites) - 1 for sites in _FORWARD)
    return dict(
        actions=1 + 9 + 36 + len(allowed),
        layouts=len(layouts),
        orbit_size=_MULTIPLICITY,
        options=len(_FORWARD),
        checked=len(layouts) * len(_FORWARD),
        labeled=factorial(9) * len(_FORWARD),
        witness_pairs=witnesses,
        reverse_options=reversed_options,
        reverse_labeled=reversed_options * factorial(9),
    )
