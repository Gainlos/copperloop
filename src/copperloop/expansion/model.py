"""Independent modal analysis of the coupled three-energy-storage network."""

from itertools import product

import numpy as np

from ..functional.spec import si
from .spec import EVENTS, REFS, SOURCE, STOCK_C, STOCK_R, TAPS, base, corners, purchase


def modes(tap, options):
    """Eliminate the connector supply node. Retain A, sensor and accessory voltages."""
    factors = np.array([[f[r] for r in REFS] for _, f in corners()])
    nominal = np.asarray([[si(o[r]) for r in REFS] for o in options])
    r1, r2, r3, c1, c2, c3 = np.moveaxis(nominal[:, None, :] * factors, -1, 0)
    g = np.zeros((*r1.shape, 4, 4))
    eye = np.identity(4)
    for a, b, r in ((0, 1, r1), (1, 2, r2), (TAPS.index(tap), 3, r3)):
        diff = eye[a] - eye[b]
        g += np.outer(diff, diff) / r[..., None, None]
    g[..., 0, 0] += 1 / SOURCE
    coeff = -g[..., 1:, 0] / g[..., 0, 0, None]
    cond = g[..., 1:, 1:] + coeff[..., None] * g[..., 0, None, 1:]
    inverse = 1 / np.sqrt(np.stack((c1, c2, c3), axis=-1))
    return cond, coeff, g[..., 0, 0], inverse


def responses(tap, options, events=EVENTS):
    matrix, coeff, total, inverse = modes(tap, options)
    cache = {}
    for event in events:
        loads = event.sensor_ohm, event.aux_ohm
        if loads not in cache:
            y = matrix + np.diag([0, 1 / loads[0], 1 / loads[1]])
            lam, q = np.linalg.eigh(inverse[..., None] * y * inverse[..., None, :])
            cache[loads] = lam * 1e-6, inverse[..., None] * q
        eig, vectors = cache[loads]
        transpose = vectors.swapaxes(-1, -2)
        inputs = coeff / SOURCE
        initial = inputs * event.start
        delta = inputs * (event.level - event.start) - np.array([0, event.sensor_a, event.aux_a])
        initial = (transpose @ initial[..., None])[..., 0] * 1e-6 / eig
        delta = (transpose @ delta[..., None])[..., 0] * 1e-6 / eig
        ramp = -np.expm1(-eig) / eig

        def step(t, rate=eig, k=ramp):
            return 0 if t <= 0 else 1 - k * np.exp(-rate * (t - 1))

        for check in event.checks:
            t = check.us
            change = step(t)
            if event.width_us:
                change = change - step(t - event.width_us)
            state = initial + delta * change
            if check.signal == "isupply":
                values = (vectors @ state[..., None])[..., 0]
                # The only source probes are in the constant short-circuit tests.
                assert event.start == event.level
                vin = event.start / (SOURCE * total) + (values * coeff).sum(-1)
                observed = (event.start - vin) / SOURCE
            else:
                index = 1 if check.signal == "vout" else 2
                observed = (vectors[..., index, :] * state).sum(-1)
            yield event, check, observed


def predict(tap, bom):
    result = {}
    names = [c for c, _ in corners()]
    for scene, check, arr in responses(tap, [bom]):
        for key, value in zip(names, arr[0], strict=True):
            result[scene.key, key, check] = float(value)
    return result


def enumerate_pairs():
    fixed = base()["bom"]
    options = [dict(fixed, R3=r, C3=c) for r, c in product(STOCK_R, STOCK_C)]
    items = []
    for tap in TAPS:
        bounds = {}
        for scene, check, arr in responses(tap, options):
            key = (
                "fault"
                if scene.key in ("accessory_fault", "near_short")
                else "startup"
                if scene.key == "startup"
                else check.signal
            )
            margins = np.minimum(arr - check.low, check.high - arr) / (check.high - check.low)
            bounds[key] = np.minimum(bounds.get(key, 1), margins)
        total = np.minimum.reduce(list(bounds.values()))
        for idx, bom in enumerate(options):
            q = purchase(bom)
            items.append(
                dict(
                    tap=tap,
                    resistor=bom["R3"],
                    capacitor=bom["C3"],
                    cost=q["cents"],
                    available=q["within_budget"] and not q["shortage"],
                    nominal=float(total[idx, 0]),
                    worst=float(total[idx].min()),
                    groups={k: float(v[idx].min()) for k, v in bounds.items()},
                )
            )
    return items
