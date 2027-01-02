"""Independent RC nodal analysis for sampled values and deterministic design search."""

from collections import Counter
from itertools import permutations

import numpy as np

from ..functional.spec import Part, Task, corners, si

BOUNDARY = {"VIN", "OUT", "GND"}


def electrical(brief, netlist, bom):
    return Task(
        brief.key,
        brief.brief,
        tuple(Part(r, a, b, (bom[r],), bom[r]) for r, (a, b) in sorted(netlist.items())),
        brief.scenarios,
    )


def graph_key(task):
    """Ignore part numbering, terminal order and internal net names. Count parallel parts."""
    other = sorted({n for p in task.parts for n in (p.a, p.b)} - BOUNDARY)
    keys = []
    for permutation in permutations(["n1", "n2"][: len(other)]):
        alias = dict(zip(other, permutation, strict=True))
        rows = []
        for p in task.parts:
            a, b = sorted(alias.get(n, n) for n in (p.a, p.b))
            rows.append(f"{p.ref[0]}({a},{b})")
        keys.append(" ".join(sorted(rows)))
    return min(keys)


def problems(task):
    pins = Counter(["VIN", "OUT", "GND", "GND"])
    edges = []
    dc = []
    for part in task.parts:
        pins.update([part.a, part.b])
        edge = {part.a, part.b}
        if part.ref[0] == "R":
            dc.append(edge)
        if "GND" not in edge:
            edges.append(edge)

    def reachable(roots, links):
        found = set(roots)
        for _ in links:
            for e in links:
                if found & e:
                    found.update(e)
        return found

    issues = [f"single_pin/{n}" for n, count in pins.items() if count == 1]
    if "OUT" not in reachable({"VIN"}, edges):
        issues.append("no_signal_path")
    for n in sorted(set(pins) - reachable(BOUNDARY, dc)):
        issues.append(f"floating_dc/{n}")
    return issues


def _system(task, options, sample_corners):
    """Assemble grounded conductance and capacitance matrices at all design corners."""
    names = ["OUT"] + sorted({n for p in task.parts for n in (p.a, p.b)} - BOUNDARY)
    size = len(names)
    shape = (len(options), len(sample_corners), size + 1, size + 1)
    g = np.zeros(shape)
    c = np.zeros(shape)
    for part in task.parts:
        incidence = np.array([int(part.a == n) - int(part.b == n) for n in names + ["VIN"]])
        stamp = np.outer(incidence, incidence)
        actual = np.array([si(opt[part.ref]) for opt in options])[:, None] * np.array(
            [s[part.ref] for _, s in sample_corners]
        )
        if part.ref[0] == "C":
            c += actual[..., None, None] * stamp
        else:
            g += stamp / actual[..., None, None]
    return g, c


def _scene(g, c, scene):
    # G is positive definite after checking DC paths. Transform the generalized
    # RC system into independent first-order modes, including algebraic nodes.
    base = g[..., :-1, :-1].copy()
    base[..., 0, 0] += 1 / scene.load_ohm
    inverse = np.linalg.inv(np.linalg.cholesky(base))
    tau, q = np.linalg.eigh(inverse @ c[..., :-1, :-1] @ inverse.swapaxes(-1, -2))
    transform = inverse.swapaxes(-1, -2) @ q
    transposed = transform.swapaxes(-1, -2)
    gv = -(transposed @ g[..., :-1, -1:])[..., 0]
    cv = -(transposed @ c[..., :-1, -1:])[..., 0]
    dv = scene.level - scene.dc
    target = gv * dv - transform[..., 0, :] * scene.sink_a
    active = tau > 1e-15
    safe = np.where(active, tau, 1.0)
    # Analytical convolution with a 1 us ramp. A pulse subtracts a delayed ramp.
    coefficient = np.where(active, (cv * dv - target * tau) * (-np.expm1(-1e-6 / safe)) * 1e6, 0)

    def step(t):
        if t <= 0:
            return 0, 0
        if t < 1:
            # The independent diagnostic sweep also samples inside each 1 us ramp.
            delta = (cv * dv - target * tau) * 1e6
            response = target * t + np.where(active, delta * (-np.expm1(-t * 1e-6 / safe)), 0)
            rate = target * 1e6 + np.where(active, delta * np.exp(-t * 1e-6 / safe) / safe, 0)
            return response, rate
        decay = coefficient * np.exp(-(t - 1) * 1e-6 / safe)
        return target + decay, -decay / safe

    for check in scene.checks:
        value, rate = step(check.us)
        if scene.width_us:
            off, off_rate = step(check.us - scene.width_us)
            value = value - off
            rate = rate - off_rate
        x = (transform @ (scene.dc * gv + value)[..., None])[..., 0]
        if check.signal == "vout":
            yield check, x[..., 0]
        elif check.signal == "isupply":
            if check.us <= 1 or (
                scene.width_us and scene.width_us <= check.us <= scene.width_us + 1
            ):
                raise ValueError("Ambiguous supply current at a ramp boundary")
            vin = scene.dc if scene.width_us and check.us > scene.width_us else scene.level
            dx = (transform @ rate[..., None])[..., 0]
            current = g[..., -1, -1] * vin + (g[..., -1, :-1] * x + c[..., -1, :-1] * dx).sum(
                axis=-1
            )
            yield check, current
        else:
            raise ValueError("Unsupported signal")


def predict(task, options):
    if problems(task):
        raise ValueError("Unmeasurable network")
    extremes = list(corners(task))
    g, c = _system(task, options, extremes)
    for scene in task.scenarios:
        for check, values in _scene(g, c, scene):
            yield scene.key, check, values


def samples(task):
    labels = [label for label, _ in corners(task)]
    return {
        (name, label, check): float(values[0, i])
        for name, check, values in predict(task, [task.initial])
        for i, label in enumerate(labels)
    }


def margins(task, options):
    limits = []
    for _, check, values in predict(task, options):
        margin = np.minimum(values - check.low, check.high - values) / (check.high - check.low)
        limits.append(margin.min(axis=1))
    return np.minimum.reduce(limits)
