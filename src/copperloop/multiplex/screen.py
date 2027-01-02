"""Analytic interval bounds and offline enumeration for the passive ADC fixtures.

This development study counts circuit choices, not independent product designs.
A missing certificate is not a measured violation. A second implementation
finds concrete corner witnesses without participating in any analytic bound.
"""

from dataclasses import asdict
from itertools import product

import numpy as np

from . import nodal
from .limits import (
    BALANCED,
    CAP_SCALE,
    CAPS,
    GATES,
    GUARDED,
    ORDER,
    PROFILES,
    RES_SCALE,
    RESISTORS,
    SHAPES,
    SUPPLY_V,
    fixture,
    validate,
)

R_GRID = np.array(list(product(RESISTORS, repeat=3)), dtype=float)
R_GRID.setflags(write=False)


def _corners(case, nominal):
    # Independent static components. ADC load and source are high/low endpoints.
    axes = (
        case.driver,
        case.driver,
        case.legacy_k,
        case.legacy_k,
        RES_SCALE,
        RES_SCALE,
        RES_SCALE,
        case.adc_k,
    )
    if nominal:
        return np.array([[sum(a) / 2 for a in axes]], dtype=float).T
    return np.array(list(product(*axes)), dtype=float).T


def _parallel(x, y):
    return x * y / (x + y)


def _dc(case, shape, triples, nominal):
    if shape not in SHAPES:
        raise ValueError("shape")
    da, db, la, lb, ma, mb, mx, adc = _corners(case, nominal)
    a, b, x = triples.T[:, :, None]
    ra, rb, rx = a * ma, b * mb, x * mx
    za, zb = _parallel(da, la), _parallel(db, lb)
    ga, gb = 1 / (ra + za), 1 / (rb + zb)
    rm = 1 / (ga + gb + (1 / rx if shape == "shunt" else 0))
    ri = rx if shape == "isolated" else 0
    ro = rm + ri
    scale = rm * adc / (adc + ro)
    va = scale * ga * la / (da + la)
    vb = scale * gb * lb / (db + lb)
    codes = (np.zeros_like(va), vb, va, va + vb)
    low = np.array([np.min(v, axis=1) for v in codes]).T
    high = np.array([np.max(v, axis=1) for v in codes]).T
    # With P clamped to either rail all incident edges are passive. Largest
    # current magnitude occurs at P=VDD with both ideal signal sources low.
    current = 1000 * (sum(SUPPLY_V) / 2 if nominal else SUPPLY_V[1]) / np.min(ro, axis=1)
    # Conservative displacement bound for each old pad, even during a transition.
    # Remove this branch; the remaining mixer as seen by it has a voltage in [0,1].
    other_a = ra + _parallel(ri, rb + zb)
    other_b = rb + _parallel(ri, ra + za)
    shift = np.maximum(np.max(za / (za + other_a), axis=1), np.max(zb / (zb + other_b), axis=1))
    zout = _parallel(adc, ro)
    # A single ADC load applies throughout the step. At fixed open-circuit
    # voltage V and output resistance R, x=load/(load+R) gives
    # V*x*(1-exp(-a/x)), a=t/(R*C)>0. Its derivative in x is positive
    # because exp(a/x) > 1+a/x. Bound both factors at MAXIMUM load R.
    at_max_load = zout[:, adc == adc.max()].min(axis=1)
    # For a direct shunt V=H/G, with G the total conductance and H the
    # two Norton injections. d log(V exp(-kG))/d driver_i has the sign of
    # (1+kG)V - (1+R_i/legacy_i). If positive throughout, the all-high
    # resistance corner also attains the worst settling residual. In each
    # branch den=R(L+D)+LD, g=(L+D)/den and h=L/den. Increasing D gives
    # dg=-h² dD and dh=-(1+R/L)h² dD. Increasing L raises h and lowers
    # g; increasing R needs only the weaker test (1+kG)V > L/(L+D).
    slope = np.inf
    if shape == "shunt":
        slope = 1 + np.maximum(ra.max(axis=1), rb.max(axis=1)) / la.min()
    return (
        low,
        high,
        current,
        shift,
        zout.min(axis=1),
        zout.max(axis=1),
        at_max_load,
        slope,
        codes[3][:, -1],
    )


def _metrics(case, dc, caps, nominal, extra_pf):
    lo, hi, current, shift, r_min, r_max, at_max_load, slope, last = dc
    if nominal:
        c_min = c_max = caps + sum(case.adc_pf) / 2
    else:
        c_min, c_max = caps * CAP_SCALE[0] + case.adc_pf[0], caps * CAP_SCALE[1] + case.adc_pf[1]
    c_min, c_max = c_min + extra_pf, c_max + extra_pf
    tau_min, tau_max = r_min * c_min / 1000, r_max * c_max / 1000
    pulse = -hi[:, 3] * np.expm1(-case.pulse_us / (at_max_load * c_min / 1000))
    monotone = lo[:, 3] * (1 + case.sample_us / tau_max) > slope
    settle = np.where(monotone, last, hi[:, 3]) * np.exp(-case.sample_us / tau_max)
    gap = (lo[:, 1:] - hi[:, :-1]).min(axis=1) - 2 * (case.adc_error + case.residual)
    values = np.column_stack((lo[:, 3], 1 - hi[:, 3], gap, current, shift, pulse, settle))
    limits = np.array(
        [
            case.min_high,
            1 - case.max_high,
            case.decoded_gap,
            case.fault_ua,
            case.legacy_shift,
            case.max_excursion,
            case.residual,
        ]
    )
    # Relative slack is used solely to select a witness. No failed gate can be traded off.
    slack = (values / limits - 1) * np.array([1, 1, 1, -1, -1, -1, -1])
    return values, slack, tau_min, tau_max


def inspect(case, design, extra_pf=0, *, nominal=False):
    """Return continuous bounds alone, or explicitly request a midpoint baseline."""
    case = validate(case, design, extra_pf)
    if type(nominal) is not bool:
        raise ValueError("nominal_flag")
    shape, a, b, x, c = design
    dc = _dc(case, shape, np.array([[a, b, x]], dtype=float), nominal)
    lo, hi = dc[:2]
    values, slack, speed, slow = _metrics(case, dc, np.array([c]), nominal, float(extra_pf))
    failed = [k for k, m in zip(GATES, slack[0], strict=True) if m < 0]
    if nominal:
        status = "nominal_fail" if failed else "nominal_pass"
    else:
        status = "uncertified" if failed else "certified"
    return dict(
        status=status,
        case=case.name,
        extra_pf=float(extra_pf),
        design=list(design),
        steady={k: [float(mn), float(mx)] for k, mn, mx in zip(ORDER, lo[0], hi[0], strict=True)},
        thresholds=((lo[0, 1:] + hi[0, :-1]) / 2).tolist(),
        tau_us=[float(speed[0]), float(slow[0])],
        metrics=dict(zip(GATES, values[0].tolist(), strict=True)),
        failures=failed,
        min_slack=float(slack.min()),
    )


def assess(case, design, extra_pf=0):
    """Separate a failed sufficiency bound from a demonstrated endpoint violation."""
    bounds = inspect(case, design, extra_pf)
    endpoint = nodal.measure(case, design, extra_pf)
    if not bounds["failures"]:
        if endpoint["failures"]:
            raise ArithmeticError("conflicting_witness")
        status = "certified"
    else:
        status = "failed" if endpoint["failures"] else "unresolved"
    return dict(status=status, bounds=bounds, endpoint=endpoint)


def search(case, shape, extra_pf=0):
    """Enumerate the entire ordered E12 grid for one public operating profile."""
    case = fixture(case, extra_pf)
    if type(shape) is not str or shape not in SHAPES:
        raise ValueError("shape")
    extra_pf = float(extra_pf)
    chunk = 512
    nr, nc = len(R_GRID), len(CAPS)
    robust_slack = np.empty((nr, nc, len(GATES)))
    nominal_slack = np.empty_like(robust_slack)
    nominal_speed = np.empty((nr, nc))
    for i in range(0, nr, chunk):
        band = slice(i, i + chunk)
        for nominal, dest in ((True, nominal_slack), (False, robust_slack)):
            dc = _dc(case, shape, R_GRID[band], nominal)
            for j, c in enumerate(CAPS):
                _, slack, tau, _ = _metrics(case, dc, c, nominal, extra_pf)
                dest[band, j, :] = slack
                if nominal:
                    nominal_speed[band, j] = tau

    def design(index):
        i, j = divmod(int(index), nc)
        return [shape, *map(int, R_GRID[i]), CAPS[j]]

    passed = np.all(robust_slack >= 0, axis=-1)
    nom = np.all(nominal_slack >= 0, axis=-1)
    fastest = design(np.argmin(np.where(nom, nominal_speed, np.inf))) if np.any(nom) else None
    robust = design(np.argmax(robust_slack.min(axis=-1))) if np.any(passed) else None
    # Counterfactual witnesses: all gates but one hold under full screening.
    failures = robust_slack < 0
    single = failures.sum(axis=-1) == 1
    witnesses = {}
    for j, label in enumerate(GATES):
        eligible = single & failures[:, :, j]
        if eligible.any():
            witnesses[label] = design(np.argmin(np.where(eligible, robust_slack[:, :, j], np.inf)))

    # The first four certificates are sharp (including the prescribed budget
    # on decoder errors). Resolve uncertain dynamic and old-pad bounds by trying
    # to exhibit a physical endpoint violation with an independent nodal model.
    candidates = np.all(robust_slack[:, :, :4] >= 0, axis=-1)
    unresolved = []
    for index in np.flatnonzero(candidates):
        sample = design(index)
        observed = nodal.measure(case, sample, extra_pf)
        if passed.flat[index]:
            if observed["failures"]:
                raise ArithmeticError("conflicting_witness")
        elif not observed["failures"]:
            unresolved.append(sample)
    witnesses = {
        k: v for k, v in witnesses.items() if nodal.measure(case, v, extra_pf)["failures"] == [k]
    }
    return dict(
        shape=shape,
        case=case.name,
        extra_pf=extra_pf,
        population=nr * nc,
        nodal_rechecks=int(candidates.sum()),
        proven_rejected=int((~passed).sum() - len(unresolved)),
        unresolved=unresolved,
        certificates=[design(i) for i in np.flatnonzero(passed)],
        by_cap={str(c): int(passed[:, j].sum()) for j, c in enumerate(CAPS)},
        triples=int(passed.any(axis=1).sum()),
        nominal_pass=int(nom.sum()),
        certified=int(passed.sum()),
        nominal_uncertified=int((nom & ~passed).sum()),
        only_gate_missed=witnesses,
        nominal_fastest=inspect(case, fastest, extra_pf) if fastest else None,
        nominal_corner_violations=nodal.measure(case, fastest, extra_pf)["failures"]
        if fastest
        else None,
        selected_corner_metrics=nodal.measure(case, robust, extra_pf)["metrics"]
        if robust
        else None,
        max_slack=inspect(case, robust, extra_pf) if robust else None,
    )


def _coupling(reference):
    """Exploratory layout proxy. The extra lumped capacitance stays fixed per trial."""
    base = {tuple(d) for d in reference["certificates"]}
    fixed = reference["max_slack"]["design"]
    rows = []
    for extra in (0, 3, 5, 8, 10, 15, 20):
        r = search(GUARDED, "shunt", extra) if extra else reference
        new = {tuple(d) for d in r["certificates"]}
        uncertain = {tuple(d) for d in r["unresolved"]}
        measured = nodal.measure(GUARDED, fixed, extra)
        rows.append(
            dict(
                extra_pf=extra,
                certified=len(new),
                unresolved=r["unresolved"],
                retained=len(base & new),
                lost_proven=len(base - new - uncertain),
                lost_unknown=len(base & uncertain),
                gained=len(new - base),
                previous_best_corner_residual=measured["metrics"]["settle"],
                previous_best_corner_violations=measured["failures"],
                current_best=r["max_slack"]["design"],
            )
        )
    return dict(profile=GUARDED.name, shape="shunt", fixed=fixed, sweep=rows)


def report():
    result = {}
    for case in PROFILES:
        result[case.name] = dict(profile=asdict(case), shapes={t: search(case, t) for t in SHAPES})
    carried = {}
    for shape, row in result["balanced"]["shapes"].items():
        if row["max_slack"]:
            carried[shape] = {
                case.name: inspect(case, row["max_slack"]["design"])["failures"]
                for case in PROFILES
            }
    return dict(
        unit="multiplex-development-1",
        extra_capacitance=_coupling(result[GUARDED.name]["shapes"]["shunt"]),
        profiles=result,
        balanced_reuse=carried,
        equal_weights=inspect(BALANCED, ("shunt", 150, 150, 1000, 150)),
    )
