"""Eight public demands. No ordering information is available to the decoder."""

from itertools import combinations

from ..transferlab.contract import need

GROUPS = {
    "M1": "01 34",
    "M2": "01 02 34",
    "M3": "01 02 13 23",
    "M4": "01 12 23 34",
    "M5": "01 02 03 12 45",
    "M6": "03 06 36 37 48",
    "M7": "01 02 12 34 56",
    "M8": "01 02 34 56 78",
}
ARMS = ("separate", "keep", "first", "lower", "shortlist", "diverse")
SEARCH = 6
VIA = 18


def pairs(name):
    return [tuple(map(int, g)) for g in GROUPS[name].split()]


def actions(groups):
    need(type(groups) is list and 1 <= len(groups) <= 5, "group_count")
    seen = set()
    for pair in groups:
        need(
            type(pair) in (tuple, list)
            and len(pair) == 2
            and all(type(n) is int for n in pair)
            and 0 <= pair[0] < pair[1] < 9
            and tuple(pair) not in seen,
            "pair",
        )
        seen.add(tuple(pair))
    required = []
    for n in range(4):
        for combo in combinations(range(9), n):
            if n < 3 or any(pair in seen for pair in combinations(combo, 2)):
                required.append(combo)
    return required
