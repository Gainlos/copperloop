"""Closed-form predictions for public passive ladders. No simulator or grader imports."""

from itertools import product

import numpy as np

from .spec import corners, si


def _decay(us, tau):
    # A 1 us linear edge is the average of delayed unit steps over 1 us.
    edge = 1e-6 / tau
    return np.exp(-(us - 1) * edge) * (-np.expm1(-edge) / edge)


def _response(task, values, scenario, check):
    load = scenario.load_ohm
    r = values["R1"]
    if "R2" in values and "C1" not in values:
        down = 1 / (1 / load + 1 / values["R2"])
        current = scenario.dc / (r + down)
        return current if check.signal == "isupply" else current * down

    dv = scenario.level - scenario.dc
    c = values["C1"]
    if "R2" not in values:
        tau = c / (1 / load + 1 / r)
        if task.parts[0].ref == "C1":
            base = 0

            def step(t):
                return dv * _decay(t, tau)
        else:
            gain = load / (r + load)
            base = scenario.dc * gain

            def step(t):
                return dv * gain * (1 - _decay(t, tau))
    else:
        # KCL for the two capacitive nodes gives a two-pole response with
        # initial derivative -Iload/C2 and known initial and final DC limits.
        r2, c2 = values["R2"], values["C2"]
        d0 = 1 + (r + r2) / load
        d1 = r * c * (1 + r2 / load) + (r + r2) * c2
        d2 = r * r2 * c * c2
        slow = (d1 + np.sqrt(d1 * d1 - 4 * d0 * d2)) / (2 * d0)
        fast = d2 / (d0 * slow)
        base = scenario.dc / d0
        final = (dv - (r + r2) * scenario.sink_a) / d0
        a = (-scenario.sink_a / c2 - final / fast) / (1 / fast - 1 / slow)

        def step(t):
            return final + a * _decay(t, slow) - (final + a) * _decay(t, fast)

    out = base + step(check.us)
    if scenario.width_us and check.us > scenario.width_us:
        out = out - step(check.us - scenario.width_us)
    return out


def predict(task, options):
    """Vectorize over catalogue selections and simultaneous tolerance corners."""
    extrema = list(corners(task))
    values = {
        p.ref: np.array([si(opt[p.ref]) for opt in options])[:, None]
        * np.array([scale[p.ref] for _, scale in extrema])[None, :]
        for p in task.parts
    }
    results = {}
    for scene in task.scenarios:
        for check in scene.checks:
            actual = _response(task, values, scene, check)
            for j, (name, _) in enumerate(extrema):
                results[scene.key, name, check] = actual[:, j]
    return results


def enumerate_options(task):
    return [
        dict(zip(task.initial, combo, strict=True))
        for combo in product(*(p.stock for p in task.parts))
    ]


def margins(task, options):
    predictions = predict(task, options)
    nominal = []
    all_conditions = []
    for (_, corner, check), actual in predictions.items():
        m = np.minimum(actual - check.low, check.high - actual) / (check.high - check.low)
        all_conditions.append(m)
        if corner == "nominal":
            nominal.append(m)
    return np.min(nominal, axis=0), np.min(all_conditions, axis=0)
