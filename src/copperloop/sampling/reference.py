"""Exhaust the v58 paired certificates and every admissible acquisition program."""

from functools import cache
from itertools import product

from ..multiplex import atlas, limits, screen
from . import dynamic
from .contract import BASE, CUTS, ERROR, MARGIN, ORDERS, READS, WAITS, WINDOWS, duration, timing


def _loads(hw):
    _, a, b = hw
    return a, 40 + b


def hardware():
    # Full v58 reference sweep with static and monotone rejection. The only
    # retained points are pairs with certificates on both actual assemblies.
    cells, _ = atlas._sweep(limits.BALANCED)
    choices = []
    pending = 0
    for a, b in product(range(1, 11), repeat=2):
        pairing = atlas._join(cells[a], cells[40 + b])
        choices.extend((recipe, a, b) for recipe in pairing.passed)
        pending += len(pairing.unknown)
    if pending or len(choices) != 28 or BASE not in choices:
        raise ArithmeticError("shared_population")
    return sorted(choices)


@cache
def _check_cuts(recipe, load):
    # Recheck the original seven gates and the frozen threshold buffer,
    # independently of the per-recipe midpoint thresholds from the atlas.
    m = screen.assess(limits.BALANCED, recipe, load)
    if m["status"] != "certified":
        raise ArithmeticError("base_certificate")
    bands = [m["bounds"]["steady"][state] for state in limits.ORDER]
    base = limits.BALANCED
    allowance = base.adc_error + base.residual + base.decoded_gap / 2
    clearance = min(
        min(t - left[1], right[0] - t) - allowance
        for t, left, right in zip(CUTS, bands[:-1], bands[1:], strict=True)
    )
    if clearance <= 1e-12:
        raise ArithmeticError("base_decoder")
    return clearance


@cache
def _reading(recipe, load, hold, option):
    sample = dynamic.assess("balanced", list(recipe), load, list(CUTS), timing(hold, option))
    if sample["corner_count"] != 2048 or sample["trials"] != 65536:
        raise ArithmeticError("coverage")
    return sample["max_error"], sample["min_margin"]


def _measure(hw, hold, option):
    v = [_reading(hw[0], load, hold, option) for load in _loads(hw)]
    return max(i[0] for i in v), min(i[1] for i in v)


def _valid(row):
    return row[0] <= ERROR and row[1] >= MARGIN


def _short(hw):
    d, a, b = hw
    return dict(design=list(d), positions=dict(A=a, B=b))


def _group(records):
    passing = [row for row in records if _valid(row[2])]
    # Show a concrete witness only for the best observed error in each group.
    hw, option, (error, margin) = min(records, key=lambda r: (r[2][0], -r[2][1], r[0], r[1]))
    return dict(
        tested=len(records),
        passed=len(passing),
        passing_boards=len({r[0] for r in passing}),
        passing_boms=len({r[0][0] for r in passing}),
        passing_schedules=len({r[1] for r in passing}),
        best=dict(
            **_short(hw),
            timing=list(option),
            max_error=round(error, 12),
            min_margin=round(margin, 12),
        ),
    )


def _contrast(order, observations):
    name, hold, base = order
    rows = observations[hold]
    groups = {k: [] for k in ("keep", "firmware", "hardware", "both")}
    for hw, option, reading in rows:
        changed = (int(hw != BASE) << 1) + int(option != base)
        groups[("keep", "firmware", "hardware", "both")[changed]].append((hw, option, reading))
    return dict(
        id=name,
        hold_pf=hold,
        starting_timing=list(base),
        groups={k: _group(v) for k, v in groups.items()},
    )


def explore():
    boards = hardware()
    clocks = list(product(WAITS, WINDOWS, READS))
    clearance = min(_check_cuts(hw[0], load) for hw in boards for load in _loads(hw))
    observations = {}
    passes = {}
    challenges = {}
    contrasts = {}
    for name, (hold, deadline, base) in ORDERS.items():
        fixture = (hold, deadline)
        if fixture not in observations:
            options = [t for t in clocks if duration(t) <= deadline]
            rows = [(hw, t, _measure(hw, hold, t)) for hw, t in product(boards, options)]
            if any(e <= ERROR and m < MARGIN for _, _, (e, m) in rows):
                raise ArithmeticError("decoder_invariant")
            observations[fixture] = rows
            challenges[str(hold)] = dict(
                deadline_us=deadline,
                options=len(options),
                tested=len(rows),
                nearest_error_boundary=round(min(abs(m[0] - ERROR) for _, _, m in rows), 12),
            )
        rows = observations[fixture]
        contrasts[name] = _contrast((name, hold, base), {hold: rows})["groups"]
        for hw, t, m in rows:
            if _valid(m):
                passes.setdefault((hw, t), []).append(name)
    counts = {n: sum(len(v) == n for v in passes.values()) for n in range(1, len(ORDERS) + 1)}
    best, key = max((len(v), k) for k, v in passes.items())
    return dict(
        candidate_boards=len(boards),
        unique_boms=len({hw[0] for hw in boards}),
        unique_combinations=sum(map(len, observations.values())),
        min_static_clearance=round(clearance, 12),
        fixtures=challenges,
        contrasts=contrasts,
        constant=dict(
            maximum=best,
            witness=dict(**_short(key[0]), timing=list(key[1])),
            covered=passes[key],
            positive_histogram={str(k): v for k, v in counts.items()},
        ),
    )
