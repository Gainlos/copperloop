"""Exact obstacle-free rectilinear length bound for the nine-key Chord panel.

Project both layers onto one plane and give vias zero length. Ignoring other
nets, obstacles and clearance cannot increase the shortest possible length.
All lengths below are integer grid steps of 1.27 mm, not a routed result.
"""

from functools import lru_cache
from heapq import heappush, heapreplace
from itertools import combinations, permutations, product

_KEYS = range(9)
_COLUMNS = {-1: (4, 8), 0: (2, 0), 1: (10, 2)}
_BITS = tuple(1 << i for i in _KEYS)
_INDEX = tuple(divmod(i, 3) for i in _KEYS)
_KEYS_XY = tuple((18 + 22 * col, 18 + 16 * row) for row, col in _INDEX)


def _span(a, b, c, d):
    """Cost on one axis for the split (a,b) | (c,d)."""
    lo, hi = sorted((a, b))
    u, v = sorted((c, d))
    return hi - lo + v - u + max(0, u - hi, lo - v)


def _tree(a, b, c, d):
    """Minimum rectilinear tree for four terminals, including degeneracies.

    Split high degree vertices and attach terminal leaves with zero-length
    edges. Suppress degree-two vertices. The resulting binary tree joins two
    pairs at two junctions. For a given split, each junction lies in the
    pair's interval on each axis, and the least connector cost is the gap.
    Moving a junction outside that interval adds twice its displacement to
    its pair, and can save at most its displacement on the connector.
    """
    return min(
        _span(a[0], p[0], q[0], r[0]) + _span(a[1], p[1], q[1], r[1])
        for p, q, r in ((b, c, d), (c, b, d), (d, b, c))
    )


@lru_cache(maxsize=1)
def _tables():
    # Each row/column contains exactly three keys. In each column's base-4
    # index a missing key has digit zero; present keys use direction + 2.
    rows = {}
    cols = {}
    for triple in combinations(_KEYS, 3):
        keys = [_KEYS_XY[i] for i in triple]
        row_pads = [(x - 2, y) for x, y in keys]
        rows[sum(_BITS[i] for i in triple)] = _tree((0, 0), *row_pads)
        for directions in product((-1, 0, 1), repeat=3):
            if 0 not in directions:
                continue
            code = sum((d + 2) << (2 * i) for i, d in zip(triple, directions, strict=True))
            pins = []
            links = 0
            for (x, y), d in zip(keys, directions, strict=True):
                # The cathode is at x+4. A reversed diode moves the column
                # onto that pad and lengthens its independent two-pin link.
                offset, length = _COLUMNS[d]
                pins.append((x + offset, y))
                links += length
            cols[code] = links + _tree((0, 0), *pins)
    return rows, cols


# Each header pin lies strictly above and left of all contacts on its net.
# Moving a virtual header (0, 0) to the real pin shortens every split by
# x_header + y_header. Their total is constant under row/column relabeling.
_HEADER = sum(6 + 2 * i + 5 for i in range(6))


def _score(slots, diodes, row_table, col_table):
    if (
        type(slots) not in (tuple, list)
        or type(diodes) not in (tuple, list)
        or len(slots) != 9
        or len(diodes) != 9
    ):
        raise ValueError("board")
    rows = [0, 0, 0]
    cols = [0, 0, 0]
    seen = used = 0
    for i in _KEYS:
        slot, d = slots[i], diodes[i]
        if type(slot) is not int or not 0 <= slot <= 8 or type(d) is not int or not -1 <= d <= 1:
            raise ValueError("board")
        seen |= _BITS[slot]
        used += d != 0
        r, c = _INDEX[slot]
        rows[r] |= _BITS[i]
        cols[c] |= (d + 2) << (2 * i)
    if seen != 511 or used > 2:
        raise ValueError("board")
    return (
        row_table[rows[0]]
        + row_table[rows[1]]
        + row_table[rows[2]]
        + col_table[cols[0]]
        + col_table[cols[1]]
        + col_table[cols[2]]
        - _HEADER
    )


def lower(slots, diodes) -> int:
    """Lower bound on total track length, excluding via penalties."""
    return _score(slots, diodes, *_tables())


def rank(items, limit) -> list[tuple[list, list]]:
    """Select unique labeled boards by (lower bound, slots, directions).

    Consume the supplied stream once in O(limit) extra space. No implicit
    symmetry expansion. A transposed assignment may change its wire bound.
    """
    if type(limit) is not int or limit < 0:
        raise ValueError("limit")
    if not limit:
        return []
    rows, cols = _tables()
    heap = []
    chosen = set()
    for slots, ds in items:
        length = _score(slots, ds, rows, cols)
        full = len(heap) == limit
        if full and length > -heap[0][0]:
            continue
        # Negate the three fields so the worst retained board is at the root.
        key = (-length, tuple(-s for s in slots), tuple(-d for d in ds))
        if key in chosen or (full and key <= heap[0]):
            continue
        if full:
            chosen.remove(heapreplace(heap, key))
        else:
            heappush(heap, key)
        chosen.add(key)
    return [([-v for v in ss], [-v for v in dd]) for _, ss, dd in sorted(heap, reverse=True)]


def _orientations(items):
    for slots, ds in items:
        if type(slots) not in (list, tuple) or len(slots) != 9:
            raise ValueError("board")
        row_ids, col_ids = {}, {}
        forward, transposed = [], []
        for s in slots:
            if type(s) is not int or not 0 <= s <= 8:
                raise ValueError("board")
            r, c = _INDEX[s]
            i = row_ids.setdefault(r, len(row_ids))
            j = col_ids.setdefault(c, len(col_ids))
            forward.append(3 * i + j)
            transposed.append(3 * j + i)
        # rank validates the full permutation and direction restrictions.
        yield forward, ds
        yield transposed, ds


def rank_orbits(items, limit) -> list[tuple[list, list]]:
    """Exact rank over all 72 labels per electrical representative.

    First occurrences of rows and columns get labels 0,1,2, yielding the
    lexicographically smallest labeled member for either orientation. Each
    such member has the same bound as its 35 siblings. An orientation whose
    minimum falls outside the first limit cannot contain a top-limit board.
    Evaluate at most 2*N + 36*limit scores and retain only O(limit) boards.
    """
    winners = rank(_orientations(items), limit)
    axes = tuple(permutations(range(3)))
    permutations_by_slot = tuple(
        tuple(3 * rows[r] + cols[c] for r, c in _INDEX) for rows in axes for cols in axes
    )
    expanded = (
        ([label[s] for s in slots], ds) for slots, ds in winners for label in permutations_by_slot
    )
    return rank(expanded, limit)
