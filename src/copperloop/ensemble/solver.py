"""Exact multi-chord decoding on a scanned 3 x 3 key matrix.

Each key is a bare contact or has one series diode. An anode on the column
allows a column to be pulled low by its row. Any reversed diode already makes
its single-key state indistinguishable from idle.

Every allowed state has at most three closed switches. A phantom low requires
a path of length three in the row-column bipartite graph. This path uses three
corners of one rectangle and adds the fourth corner to its signature iff the
middle switch has no diode. All non-phantom signatures are the true key sets.
Thus a collision is exactly two permitted triples in the SAME rectangle with
unprotected middle switches. Each rectangle gives a small vertex-cover test:
all but at most one of its permitted middle switches must have a diode.
"""

from functools import lru_cache
from itertools import combinations, permutations
from math import factorial

_KEYS = range(9)
_AXES = tuple(permutations(range(3)))
_ORBIT = 2 * factorial(3) ** 2
_SITES = ((),) + tuple(combinations(_KEYS, 1)) + tuple(combinations(_KEYS, 2))
_ALL = (1 << len(_SITES)) - 1
_SIZES = tuple(sum(1 << i for i, sites in enumerate(_SITES) if len(sites) == n) for n in range(3))


def _bits(keys):
    return sum(1 << k for k in keys)


def _normalize(pairs):
    if isinstance(pairs, (str, bytes, dict)):
        raise ValueError("expected a collection of unordered key pairs")
    result = set()
    try:
        for pair in pairs:
            if type(pair) not in (tuple, list, set, frozenset) or len(pair) != 2:
                raise ValueError("each modifier pair must contain two keys")
            if any(type(k) is not int or k not in _KEYS for k in pair):
                raise ValueError("key IDs must be integers in 0..8")
            a, b = sorted(pair)
            if a == b or (a, b) in result:
                raise ValueError("repeated key or repeated modifier pair")
            result.add((a, b))
    except TypeError as exc:
        raise ValueError("expected a collection of unordered key pairs") from exc
    return tuple(sorted(result))


def _triples(order):
    return {_bits((a, b, c)) for a, b in order for c in _KEYS if c != a and c != b}


def _rectangle(a, b, c, d):
    """Return opposite pairs, sorted both within and across the diagonals."""
    return tuple(sorted((tuple(sorted((a, d))), tuple(sorted((b, c))))))


@lru_cache(maxsize=1)
def _geometry():
    # Fix key zero in the top left. Sort the other two columns by the top
    # row and the other two rows by the left column. Order the two remaining
    # axis choices by comparing keys immediately right of and below zero.
    # These strict tests select exactly one of 3! * 3! * 2 labeled layouts.
    shapes = {}
    layouts = []
    rectangles = [
        (3 * r + c, 3 * r + v, 3 * t + c, 3 * t + v)
        for r, t in combinations(range(3), 2)
        for c, v in combinations(range(3), 2)
    ]
    for tail in permutations(range(1, 9)):
        at = (0, *tail)
        if at[1] > at[2] or at[3] > at[6] or at[1] > at[3]:
            continue
        slots = [0] * 9
        for slot, key in enumerate(at):
            slots[key] = slot
        ids = []
        for a, b, c, d in rectangles:
            shape = _rectangle(at[a], at[b], at[c], at[d])
            ids.append(shapes.setdefault(shape, len(shapes)))
        layouts.append((tuple(slots), tuple(ids)))
    if len(layouts) * _ORBIT != factorial(9) or len(shapes) != 378:
        raise ArithmeticError("invalid placement quotient")
    return tuple(layouts), tuple(shapes)


@lru_cache(maxsize=512)
def _options(centers):
    # Bit i denotes the i-th set of zero, one, or two forward diode keys.
    return sum(
        1 << i for i, sites in enumerate(_SITES) if (centers & ~_bits(sites)).bit_count() <= 1
    )


def _compile(order):
    layouts, shapes = _geometry()
    allowed = _triples(order)
    masks = []
    for (a, d), (b, c) in shapes:
        # The missing corner is opposite the middle of the three-edge path.
        full = _bits((a, b, c, d))
        centers = 0
        for middle, missing in ((a, d), (d, a), (b, c), (c, b)):
            if (full ^ (1 << missing)) in allowed:
                centers |= 1 << middle
        masks.append(_options(centers))
    return layouts, masks


def _enumerate(layouts, masks):
    for slots, ids in layouts:
        live = _ALL
        for idx in ids:
            live &= masks[idx]
            if not live:
                break
        yield slots, ids, live


def _board(slots, bit):
    keys = _SITES[bit.bit_length() - 1]
    return list(slots), [int(k in keys) for k in _KEYS]


def iter_feasible(pairs, count=None):
    """Yield independent (slots, diodes) lists, one per 72-layout orbit.

    count is None for all feasible designs or an exact diode count in 0..2.
    Key IDs and diode locations are preserved. For actual PCB optimization,
    expand each representative if row, column, or transpose affects the cost.
    """
    if count is not None and (type(count) is not int or count not in (0, 1, 2)):
        raise ValueError("invalid diode count")
    requested = _ALL if count is None else _SIZES[count]
    for slots, _, live in _enumerate(*_compile(_normalize(pairs))):
        live &= requested
        while live:
            bit = live & -live
            yield _board(slots, bit)
            live ^= bit


def expand(slots, diodes):
    """Yield every labeled representative equivalent for ideal digital decoding."""
    if (
        type(slots) is not list
        or any(type(x) is not int for x in slots)
        or sorted(slots) != list(_KEYS)
        or type(diodes) is not list
        or len(diodes) != 9
        or any(type(d) is not int or d not in (0, 1) for d in diodes)
        or sum(diodes) > 2
    ):
        raise ValueError("expected a permutation and at most two forward diodes")
    coords = [divmod(slot, 3) for slot in slots]
    for rows in _AXES:
        for cols in _AXES:
            yield [3 * rows[r] + cols[c] for r, c in coords], diodes.copy()
            # Transpose and reverse every edge. Paths from a column to a
            # grounded row are then exactly the transposed original paths.
            yield [3 * cols[c] + rows[r] for r, c in coords], diodes.copy()


def iter_obstructions(pairs):
    """Yield a covering certificate for each layout with no solution.

    Return (slots, conflicts), where conflicts lists pairs of allowed actions.
    In each pair, the two actions have identical readings if the middle
    switches in their three-edge paths both lack a diode. Every one of the
    46 permitted hardware choices collides on at least one of these pairs.
    """
    order = _normalize(pairs)
    allowed = _triples(order)
    layouts, masks = _compile(order)
    _, shapes = _geometry()
    for slots, ids, live in _enumerate(layouts, masks):
        if live:
            continue
        remaining = _ALL
        conflicts = []
        for i in ids:
            (a, d), (b, c) = shapes[i]
            corners = (a, b, c, d)
            competing = []
            for center, excluded in zip(corners, reversed(corners), strict=True):
                action = tuple(sorted(k for k in corners if k != excluded))
                if _bits(action) in allowed:
                    competing.append((center, action))
            for (x, left), (y, right) in combinations(competing, 2):
                survivors = remaining & _options(_bits((x, y)))
                if survivors != remaining:
                    conflicts.append((left, right))
                    remaining = survivors
            if not remaining:
                break
        if remaining:
            raise ArithmeticError("incomplete collision certificate")
        yield list(slots), conflicts


def solve(pairs):
    """Exact labeled counts, first minimum-diode witness, and an exclusion tally.

    Empty input permits only idle, singles and doubles. All counts include
    arbitrary key-to-slot permutations, with one shared arbitrary decoder for
    the entire order. The decoder itself is not counted as a hardware choice.
    """
    order = _normalize(pairs)
    layouts, masks = _compile(order)
    representatives = [0, 0, 0]
    witnesses = [None, None, None]
    impossible = {i for i, mask in enumerate(masks) if not mask}
    local = joint = 0
    for slots, ids, live in _enumerate(layouts, masks):
        if not live:
            if impossible.isdisjoint(ids):
                joint += 1
            else:
                local += 1
            continue
        for count, mask in enumerate(_SIZES):
            available = live & mask
            representatives[count] += available.bit_count()
            if available and witnesses[count] is None:
                placement, parts = _board(slots, available & -available)
                witnesses[count] = dict(slots=placement, diodes=parts)
    minimum = next((i for i, n in enumerate(representatives) if n), None)
    return dict(
        counts=[n * _ORBIT for n in representatives],
        minimum=minimum,
        witness=None if minimum is None else witnesses[minimum],
        actions=46 + len(_triples(order)),
        representatives=representatives,
        orbit_size=_ORBIT,
        layouts=len(layouts),
        blocked_by_rectangle=local,
        blocked_by_combination=joint,
        feasible_layouts=len(layouts) - local - joint,
    )
