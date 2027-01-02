"""Finite-corner verification by direct KCL, independent of the search and bounds.

Each corner keeps the same source resistance throughout each transition. All
voltages are normalized to the common supply, except supply_v itself. There is
one capacitor node. This is not a switched-capacitor or hardware safety model.
"""

from itertools import product

import numpy as np

from .limits import CAP_SCALE, ORDER, RES_SCALE, SUPPLY_V, validate


def _peak(values):
    return tuple(map(int, np.unravel_index(values.argmax(), values.shape)))


class _Batch:
    """Solve 256 resistance configurations together. Expand C and supply on demand."""

    def __init__(self, case, design, extra_pf):
        self.case = validate(case, design, extra_pf)
        self.shape, ra, rb, rx, self.cap = design
        self.extra = float(extra_pf)
        axes = (
            self.case.driver,
            self.case.driver,
            self.case.legacy_k,
            self.case.legacy_k,
            *(tuple(v * m for m in RES_SCALE) for v in (ra, rb, rx)),
            self.case.adc_k,
        )
        self.parameters = np.array(list(product(*axes)), dtype=float)
        d1, d2, l1, l2, a, b, x, rp = self.parameters.T
        n = 3 if self.shape == "shunt" else 4
        p = n - 1
        g = np.zeros((len(d1), n, n))

        def branch(i, j, r):
            g[:, i, i] += 1 / r
            if j is not None:
                g[:, j, j] += 1 / r
                g[:, i, j] -= 1 / r
                g[:, j, i] -= 1 / r

        for i, d, load, r in ((0, d1, l1, a), (1, d2, l2, b)):
            branch(i, None, d)
            branch(i, None, load)
            branch(i, 2, r)
        branch(2, None if self.shape == "shunt" else p, x)
        rhs = np.zeros((len(d1), n, 5))
        rhs[:, 0, :4] = np.array([0, 0, 1, 1]) / d1[:, None]
        rhs[:, 1, :4] = np.array([0, 1, 0, 1]) / d2[:, None]
        rhs[:, p, 4] = 1  # unit current test with inputs grounded
        self.baseline = (
            rhs[:, :2, :4] / np.stack([1 / d1 + 1 / l1, 1 / d2 + 1 / l2], axis=1)[:, :, None]
        )

        # For a fixed state every old node is affine in P. Clamping each rail
        # bounds its displacement even between states and with P disconnected.
        old = []
        amps = []
        for rail in (0, 1):
            driven = np.linalg.solve(g[:, :p, :p], rhs[:, :p, :4] - rail * g[:, :p, p, None])
            old.append(driven[:, :2, :])
            amps.append((g[:, p, None, :p] @ driven)[:, 0, :] + rail * g[:, p, p, None])
        self.clamp = np.stack(old, axis=1)
        self.current = np.stack(amps, axis=1)  # mA per V applied at the fixture
        branch(p, None, rp)
        sol = np.linalg.solve(g, rhs)
        self.dc = sol[:, [0, 1, p], :4]
        self.z = sol[:, p, 4]  # loaded resistance from 1 mA with ideal sources grounded
        self.jumps = np.ptp(self.dc[:, 2, :], axis=1)

    def _tau(self, cap, pad):
        return self.z * (self.cap * CAP_SCALE[cap] + self.case.adc_pf[pad] + self.extra) * 1e-3

    def _transient(self, cap, pad):
        tau = self._tau(cap, pad)
        return (
            tau,
            -self.jumps * np.expm1(-self.case.pulse_us / tau),
            self.jumps * np.exp(-self.case.sample_us / tau),
        )

    def summary(self):
        case = self.case
        v = self.dc[:, 2, :]
        low, high = v.min(axis=0), v.max(axis=0)
        gap = float(np.min(low[1:] - high[:-1]) - 2 * (case.adc_error + case.residual))
        fast, pulse, _ = self._transient(0, 0)
        slow, _, settle = self._transient(1, 1)
        fault = np.abs(self.current) * 1000 * SUPPLY_V[1]
        shift = np.abs(self.clamp - self.baseline[:, None, :, :])
        metrics = dict(
            span=float(low[-1]),
            headroom=1 - float(high[-1]),
            gap=gap,
            fault=float(fault.max()),
            legacy=float(shift.max()),
            glitch=float(pulse.max()),
            settle=float(settle.max()),
        )
        failed = dict(
            span=low[-1] < case.min_high,
            headroom=high[-1] > case.max_high,
            gap=gap < case.decoded_gap,
            fault=metrics["fault"] > case.fault_ua,
            legacy=metrics["legacy"] > case.legacy_shift,
            glitch=metrics["glitch"] > case.max_excursion,
            settle=metrics["settle"] > case.residual,
        )
        failures = [k for k, v in failed.items() if v]

        def witness(index, tail=0, **detail):
            return dict(corner=f"c{8 * int(index) + tail:04d}", **detail)

        w = {}
        for i, state in enumerate(ORDER):
            w["low_" + state] = witness(v[:, i].argmin(), state=state)
            w["high_" + state] = witness(v[:, i].argmax(), state=state)
        index, rail, state = _peak(fault)
        w["fault"] = witness(index, 1, rail=str(rail), state=ORDER[state])
        index, rail, pin, state = _peak(shift)
        w["legacy"] = witness(index, rail=str(rail), pin="AB"[pin], state=ORDER[state])
        w["fast"] = witness(fast.argmin())
        w["slow"] = witness(slow.argmax(), 6)
        w["glitch"] = witness(pulse.argmax(), state="11", initial="00")
        w["settle"] = witness(settle.argmax(), 6, state="11", initial="00")
        return dict(
            status="failed" if failures else "endpoint_pass",
            metrics=metrics,
            failures=failures,
            tau_us=[float(fast.min()), float(slow.max())],
            bands=np.column_stack((low, high)).tolist(),
            thresholds=((low[1:] + high[:-1]) / 2).tolist(),
            witnesses=w,
            corner_count=len(self.parameters) * 8,
        )

    def records(self, selected=None):
        # Three least significant bits are capacitor scale, pad pF and VDD.
        responses = {(i, j): self._transient(i, j) for i, j in product(range(2), repeat=2)}
        for s, values in enumerate(self.parameters.tolist()):
            d1, d2, l1, l2, a, b, x, rp = values
            for tail in range(8):
                ident = f"c{8 * s + tail:04d}"
                if selected is not None and ident not in selected:
                    continue
                cap, pad = tail >> 2, (tail >> 1) & 1
                supply = SUPPLY_V[tail & 1]
                tau, glitch, settle = responses[cap, pad]
                clamp = {}
                for rail in (0, 1):
                    current = self.current[s, rail] * supply * 1000
                    clamp[str(rail)] = dict(
                        zip(
                            ORDER, np.vstack((self.clamp[s, rail], current)).T.tolist(), strict=True
                        )
                    )
                yield dict(
                    id=ident,
                    shape=self.shape,
                    driver_k=[d1, d2],
                    legacy_k=[l1, l2],
                    a_k=a,
                    b_k=b,
                    x_k=x,
                    adc_k=rp,
                    c_pf=self.cap * CAP_SCALE[cap],
                    adc_pf=self.case.adc_pf[pad],
                    extra_pf=self.extra,
                    supply_v=supply,
                    sample_us=self.case.sample_us,
                    pulse_us=self.case.pulse_us,
                    dc=dict(zip(ORDER, self.dc[s].T.tolist(), strict=True)),
                    baseline=dict(zip(ORDER, self.baseline[s].T.tolist(), strict=True)),
                    clamp=clamp,
                    tau_us=float(tau[s]),
                    glitch=float(glitch[s]),
                    settle=float(settle[s]),
                )


def measure(case, design, extra_pf=0):
    """Return finite endpoint evidence. A pass alone is not a continuous certificate."""
    return _Batch(case, design, extra_pf).summary()


def corners(case, design, extra_pf=0):
    """Return an iterator over 2,048 complete physical corner records."""
    return _Batch(case, design, extra_pf).records()


def spice_cases(case, design, extra_pf=0):
    """Recompute endpoint witnesses and their inputs without trusting an external report."""
    batch = _Batch(case, design, extra_pf)
    labels = {}
    for target, meta in batch.summary()["witnesses"].items():
        labels.setdefault(meta["corner"], []).append(target)
    return [dict(row, targets=labels[row["id"]]) for row in batch.records(labels)]
