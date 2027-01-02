"""Development-only feasibility atlas for the passive two-input monitor.

A recipe is a topology, three *ordered* resistors and one capacitor. The
catalogue and all engineering decisions come from the public fixture and
reference checks. No participant, archived results or board files are read.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from itertools import groupby, product
from math import isfinite

import numpy as np

from copperloop.multiplex import limits, screen

_SLOTS = tuple(range(1, 11))
_CABLE = 40
_DIGITS = 12
_GUARD = 1e-12
_PER_SHAPE = len(limits.RESISTORS) ** 3 * len(limits.CAPS)
_POPULATION = len(limits.SHAPES) * _PER_SHAPE


@dataclass
class _Cell:
    # Keys exist only during enumeration. No public API returns the full set.
    passed: dict = field(default_factory=dict)
    unknown: set = field(default_factory=set)


@dataclass(frozen=True)
class _Point:
    design: tuple
    sites: tuple
    margin: float
    cuts: tuple

    @property
    def cost(self):
        return sum(self.sites)


def _survivors(case, shape):
    """Eliminate only demonstrated static violations, not loose dynamic bounds."""
    if limits.GATES != ("span", "headroom", "gap", "fault", "legacy", "glitch", "settle"):
        raise ValueError("static_gate_order")
    grid = np.array(list(product(limits.RESISTORS, repeat=3)), dtype=float)
    for start in range(0, len(grid), 512):
        batch = grid[start : start + 512]
        dc = screen._dc(case, shape, batch, False)
        # Neither nominal C nor added capacitance affects the first four columns.
        _, slack, _, _ = screen._metrics(case, dc, limits.CAPS[0], False, 0)
        static = slack[:, :4]
        if not np.isfinite(static).all():
            raise ArithmeticError("nonfinite_static_gate")
        for row in batch[(static >= -_GUARD).all(axis=1)]:
            for cap in limits.CAPS:
                yield (shape, *map(int, row), cap)


def _violations(case, endpoint):
    """The endpoint checker supplies actual violations, not merely loose bounds."""
    thresholds = (
        case.min_high,
        1 - case.max_high,
        case.decoded_gap,
        case.fault_ua,
        case.legacy_shift,
        case.max_excursion,
        case.residual,
    )
    definite = set()
    for i, (gate, limit) in enumerate(zip(limits.GATES, thresholds, strict=True)):
        raw = endpoint["metrics"][gate] / limit - 1
        if not isfinite(raw):
            raise ArithmeticError("nonfinite_endpoint")
        if (raw if i < 3 else -raw) < -_GUARD:
            if gate not in endpoint["failures"]:
                raise ArithmeticError("endpoint_mismatch")
            definite.add(gate)
    return definite


def _measurement(case, design, extra):
    answer = screen.assess(case, design, extra)
    failed = _violations(case, answer["endpoint"])
    if failed:
        if answer["status"] != "failed":
            raise ArithmeticError("status_mismatch")
        return failed, None
    if answer["status"] != "certified":
        return set(), None
    bounds = answer["bounds"]
    cuts = tuple(round(c, _DIGITS) for c in bounds["thresholds"])
    bands = [bounds["steady"][name] for name in limits.ORDER]
    allowance = case.adc_error + case.residual + case.decoded_gap / 2
    clearance = min(
        min(t - lo[1], hi[0] - t) - allowance
        for t, lo, hi in zip(cuts, bands[:-1], bands[1:], strict=True)
    )
    if not all(
        map(isfinite, (*cuts, *(v for pair in bands for v in pair), bounds["min_slack"], clearance))
    ):
        raise ArithmeticError("nonfinite_bounds")
    if bounds["min_slack"] <= _GUARD or clearance <= _GUARD:
        return set(), None
    return set(), (float(bounds["min_slack"]), cuts)


def _sweep(case):
    """Evaluate each distinct load once, plus B loads only on the balanced fixture."""
    extras = _SLOTS if case is not limits.BALANCED else _SLOTS + tuple(_CABLE + n for n in _SLOTS)
    cells = {e: _Cell() for e in extras}
    stats = dict(loads=len(extras), static_survivors=0, early_rejections=0, assessments=0)
    for shape in limits.SHAPES:
        for design in _survivors(case, shape):
            stats["static_survivors"] += 1
            # Extra C only slows this single pole. A settling violation at the
            # smallest C persists above it. A pulse violation at largest C
            # persists below it. A loose upper estimate never triggers pruning.
            left = _measurement(case, design, extras[0])
            stats["assessments"] += 1
            if left[0] - {"glitch"}:
                stats["early_rejections"] += 1
                continue
            right = _measurement(case, design, extras[-1])
            stats["assessments"] += 1
            if right[0] - {"settle"}:
                stats["early_rejections"] += 1
                continue
            for e, cell in cells.items():
                if e == extras[0]:
                    failed, proof = left
                elif e == extras[-1]:
                    failed, proof = right
                else:
                    failed, proof = _measurement(case, design, e)
                    stats["assessments"] += 1
                if proof:
                    cell.passed[design] = proof
                elif not failed:
                    cell.unknown.add(design)
    stats["static_rejections"] = _POPULATION - stats["static_survivors"]
    return cells, stats


def _join(first, second):
    """Identical ordered BOM, orientation and single set of decoding thresholds."""
    out = _Cell()
    for recipe in first.passed.keys() & second.passed.keys():
        a, cuts = first.passed[recipe]
        b, other = second.passed[recipe]
        if cuts != other:
            # With the same DC fixture the recommended cuts cannot depend on C.
            raise ArithmeticError("decoder_inconsistent")
        out.passed[recipe] = (min(a, b), cuts)
    both = (first.unknown | first.passed.keys()) & (second.unknown | second.passed.keys())
    out.unknown = both - out.passed.keys()
    return out


def _positions(sites):
    return dict(zip(("A", "B")[: len(sites)], sites, strict=True))


def _partition(total, passed, unknown):
    if min(total - passed - unknown, passed, unknown) < 0:
        raise ArithmeticError("counts")
    return dict(total=total, certified=passed, unresolved=unknown, failed=total - passed - unknown)


def _public(point, ties, show=False):
    result = dict(
        cost=point.cost,
        min_slack=round(point.margin, _DIGITS),
        positions=_positions(point.sites),
        shape=point.design[0],
        ties=ties,
    )
    if show:
        result.update(design=list(point.design), thresholds=list(point.cuts))
    return result


def _front(points, show=False):
    """One representative per nondominated objective pair. Keep multiplicities."""
    ranked = sorted(points, key=lambda p: (p.cost, -round(p.margin, _DIGITS), p.sites, p.design))
    frontier = []
    best = None
    for _, items in groupby(ranked, key=lambda p: p.cost):
        group = list(items)
        leader = group[0]
        margin = round(leader.margin, _DIGITS)
        if not frontier or margin > frontier[-1]["min_slack"]:
            ties = sum(round(p.margin, _DIGITS) == margin for p in group)
            frontier.append(_public(leader, ties))
            best = _public(leader, ties, show)
    return dict(frontier=frontier, best=best)


def _summary(cells, shape=None, show=False):
    def include(d):
        return shape is None or d[0] == shape

    total = _POPULATION if shape is None else _PER_SHAPE
    points = []
    per_site = {}
    passed = set()
    unknown = set()
    unresolved_count = 0
    for sites, cell in cells.items():
        items = [_Point(d, sites, m, cuts) for d, (m, cuts) in cell.passed.items() if include(d)]
        pending = {d for d in cell.unknown if include(d)}
        points.extend(items)
        passed.update(p.design for p in items)
        unknown.update(pending)
        unresolved_count += len(pending)
        best = max((round(p.margin, _DIGITS) for p in items), default=None)
        per_site[sites] = dict(_partition(total, len(items), len(pending)), best_min_slack=best)
    unique = _partition(total, len(passed), len(unknown - passed))
    unique.update(ever_unresolved=len(unknown), both=len(passed & unknown))
    overall = dict(
        combinations=_partition(total * len(cells), len(points), unresolved_count),
        unique=unique,
        sites_with_certificate=sum(row["certified"] > 0 for row in per_site.values()),
        **_front(points, show),
    )
    return overall, per_site


def _scenario(profile, cells, show):
    overall, counts = _summary(cells, show=show)
    by_shape = {}
    split = {}
    for shape in limits.SHAPES:
        by_shape[shape], split[shape] = _summary(cells, shape)
    table = []
    for sites in sorted(cells):
        loads = _positions(sites)
        if len(sites) == 2:
            loads["B"] += _CABLE
        table.append(
            dict(
                positions=_positions(sites),
                extra_pf=loads,
                cost=sum(sites),
                by_shape={t: split[t][sites] for t in limits.SHAPES},
                **counts[sites],
            )
        )
    return dict(profile=profile, cells=table, by_shape=by_shape, **overall)


def report(*, include_witness=False):
    """Return JSON-ready public statistics. Opt in to one development witness per job."""
    if type(include_witness) is not bool:
        raise ValueError("witness_flag")
    scenarios = {}
    pruning = {}
    for profile in limits.PROFILES:
        cells, pruning[profile.name] = _sweep(profile)
        single = {(n,): cells[n] for n in _SLOTS}
        scenarios[profile.name] = _scenario(profile.name, single, include_witness)
        if profile is limits.BALANCED:
            paired = {
                (a, b): _join(cells[a], cells[_CABLE + b]) for a, b in product(_SLOTS, repeat=2)
            }
            scenarios["shared"] = _scenario(profile.name, paired, include_witness)
    return dict(
        schema="multiplex.development.atlas.v1",
        population=_POPULATION,
        methods=dict(
            guard=_GUARD,
            digits=_DIGITS,
            cost="sum_of_site_numbers",
            margin="minimum_relative_bound_slack",
            shared_extra_pf=_CABLE,
            included_best_witnesses=include_witness,
        ),
        pruning=pruning,
        scenarios=scenarios,
    )


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, allow_nan=False, separators=(",", ":")))
