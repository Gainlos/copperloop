"""Transparent controls. Solve single-pole responses or a shared DC load budget."""

from dataclasses import dataclass, replace
from itertools import product

from ..functional.spec import corners, si
from ..sense import solver as single_pole

ARMS = ("unchanged", "local", "joint", "alternate")


def _equivalent(task):
    # The physical names differ. Supply, shunt and filter elements occupy the same roles.
    names = ("R1", "R2", "C2")
    return replace(
        task, parts=tuple(replace(p, ref=n) for p, n in zip(task.parts, names, strict=True))
    )


def predicted(bench, choices):
    """Return a separate prediction for each of the native measurements."""
    task = bench.circuit
    if bench.dynamic:
        eq = _equivalent(task)
        mapped = {new: choices[old] for old, new in zip(task.initial, eq.initial, strict=True)}
        return {k: float(v[0]) for k, v in single_pole.predictions(eq, [mapped])}
    data = {}
    for label, scale in corners(task):
        for scene in task.scenarios:
            amps = 0.0
            for index, branch in enumerate(bench.branches):
                a = si(choices[branch.series]) * scale[branch.series]
                b = si(choices[branch.shunt]) * scale[branch.shunt]
                parallel = b * scene.load_ohm / (b + scene.load_ohm)
                current = scene.dc / (a + parallel)
                amps += current
                data[scene.key, label, scene.checks[index]] = parallel * current
            data[scene.key, label, scene.checks[-1]] = amps
    return data


@dataclass(frozen=True)
class Pair:
    top: str
    down: str
    margin: float
    peak: float


def feasible_pairs(bench, index):
    """For a passive divider the per-output bounds are monotone in both resistances."""
    task = bench.circuit
    p, q = task.parts[index * 2 : index * 2 + 2]
    pairs = []
    for top, down in product(p.stock, q.stock):
        margin = 1.0
        peak = 0.0
        for scene in task.scenarios:
            check = scene.checks[index]
            for u, v in product((0.99, 1.01), repeat=2):
                a = si(top) * u
                b = 1 / (1 / (si(down) * v) + 1 / scene.load_ohm)
                amps = scene.dc / (a + b)
                out = b * amps
                peak = max(peak, amps)
                margin = min(
                    margin, min(out - check.low, check.high - out) / (check.high - check.low)
                )
        if margin >= 0:
            pairs.append(Pair(top, down, margin, peak))
    return sorted(pairs, key=lambda r: (-r.margin, r.top, r.down))


def _joined(bench, sets):
    limit = bench.circuit.scenarios[0].checks[-1].high
    for combo in product(*sets):
        labels = tuple(s for p in combo for s in (p.top, p.down))
        if len(set(labels)) > bench.max_labels:
            continue
        total = sum(p.peak for p in combo)
        if total <= limit:
            margin = min(min(p.margin for p in combo), (limit - total) / limit)
            yield margin, labels


def ranked(bench):
    options = [feasible_pairs(bench, i) for i in range(len(bench.branches))]
    return sorted(_joined(bench, options), key=lambda item: (-item[0], item[1]))


def solve(bench, arm):
    if arm not in ARMS:
        raise ValueError("Unknown receiver policy")
    task = bench.circuit
    if arm == "unchanged":
        return task.initial
    if bench.dynamic:
        role = {"local": "dc", "joint": "robust", "alternate": "alternate"}[arm]
        by_role = single_pole.solve(_equivalent(task), role)
        labels = by_role.values()
    elif arm == "local":
        pairs = [feasible_pairs(bench, i)[0] for i in range(len(bench.branches))]
        labels = [s for pair in pairs for s in (pair.top, pair.down)]
    else:
        options = ranked(bench)
        if len(options) < 2:
            raise RuntimeError("Missing alternate feasible selection")
        _, labels = options[int(arm == "alternate")]
    return dict(zip(task.initial, labels, strict=True))
