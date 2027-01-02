"""Public SNS07 design proposal from PLAN.md and the supplied catalogue only."""

from itertools import product
from math import expm1, isfinite, log, log1p

# Synthetic work-order settings. The two capacitance factors already include the
# assumed aggregate variation, so the catalogue's nominal tolerance is not applied.
R8, R11 = 10_000, 2_490
R_FACTORS = (0.99, 1.01)
SOURCES = (0, 100)
LOADS = (1_000_000, None)
C_FACTORS = (0.8, 1.2)
HIGH_V, FREQUENCY = 3.3, 20_000
STEP_LIMIT_MS, RIPPLE_LIMIT_MV = 15.0, 3.6
GAIN_MIN, GAIN_MAX, PEAK_LIMIT_MA = 0.190, 0.205, 0.34


def _corners():
    for a, b, source, load, scale in product(R_FACTORS, R_FACTORS, SOURCES, LOADS, C_FACTORS):
        series = R8 * a + source
        shunt = 1 / (1 / (R11 * b) + (1 / load if load else 0))
        gain = shunt / (series + shunt)
        resistance = gain * series
        # Let d be the half-cycle decay. At periodic steady state the span is
        # H(1-d)/(1+d) for H = HIGH_V * gain. Invert the allowed span for tau.
        height = HIGH_V * gain
        span = RIPPLE_LIMIT_MV / 1000
        min_tau = 0.0 if height <= span else 0.5 / FREQUENCY / log1p(2 * span / (height - span))
        max_tau = STEP_LIMIT_MS / 1000 / log(20)
        yield dict(
            limits=dict(
                r8_factor=a, r11_factor=b, source_ohm=source, load_ohm=load, c_factor=scale
            ),
            gain=gain,
            peak_ma=HIGH_V * 1000 / series,
            height=height,
            seconds_per_uf=resistance * scale * 1e-6,
            lower_uf=min_tau * 1e6 / (resistance * scale),
            upper_uf=max_tau * 1e6 / (resistance * scale),
        )


def _part(item):
    status = item["lifecycle"]
    nrnd = status is not None and "NRND" in status.upper()
    current = status in {"Production", "Active"}
    return dict(
        mpn=item["mpn"],
        manufacturer_status=status,
        distributor_status=item["distributor"],
        nrnd=nrnd,
        eligible_for_proposal=current or status is None,
        manufacturer_current=current,
    )


def _estimate(uf, parts, corners, static_failures):
    t95 = ripple = 0.0
    for point in corners:
        tau = point["seconds_per_uf"] * uf
        rise = -expm1(-0.5 / FREQUENCY / tau)
        ripple = max(ripple, 1000 * point["height"] * rise / (2 - rise))
        t95 = max(t95, 1000 * log(20) * tau)
    failed = list(static_failures)
    if t95 > STEP_LIMIT_MS:
        failed.append("settling")
    if ripple > RIPPLE_LIMIT_MV:
        failed.append("ripple")
    ranked = sorted(
        parts,
        key=lambda p: (not p["eligible_for_proposal"], not p["manufacturer_current"], p["mpn"]),
    )
    return dict(
        nominal_uf=uf,
        estimated_t95_ms_max=round(t95, 12),
        estimated_ripple_mv_max=round(ripple, 12),
        worst_limit_fraction=round(max(t95 / STEP_LIMIT_MS, ripple / RIPPLE_LIMIT_MV), 12),
        failed=failed,
        parts=ranked,
    )


def select(items):
    """Choose a development proposal. Every disposition still needs human review."""
    groups = {}
    for key, item in items.items():
        uf = item["uf"]
        if (
            not isinstance(key, str)
            or not key
            or item["mpn"] != key
            or type(uf) not in (float, int)
            or not isfinite(uf)
            or uf <= 0
        ):
            raise ValueError("invalid_catalogue_item")
        groups.setdefault(uf, []).append(_part(item))

    corners = list(_corners())
    lower = max(corners, key=lambda p: p["lower_uf"])
    upper = min(corners, key=lambda p: p["upper_uf"])
    gains = [p["gain"] for p in corners]
    peak = max(p["peak_ma"] for p in corners)
    static = []
    if min(gains) < GAIN_MIN or max(gains) > GAIN_MAX:
        static.append("gain")
    if peak > PEAK_LIMIT_MA:
        static.append("peak_current")

    ranking = [_estimate(uf, parts, corners, static) for uf, parts in groups.items()]
    ranking.sort(
        key=lambda row: (bool(row["failed"]), row["worst_limit_fraction"], row["nominal_uf"])
    )
    passing = [row for row in ranking if not row["failed"]]
    winner = next(
        (part for row in passing for part in row["parts"] if part["eligible_for_proposal"]), None
    )
    if winner:
        reason = "development_proposal"
    elif passing:
        reason = "no_eligible_lifecycle"
    elif not ranking:
        reason = "empty_catalogue"
    else:
        reason = "no_feasible_nominal_value"
    review = ["procurement_unverified", "effective_capacitance_not_guaranteed"]
    if winner is None:
        review.append(reason)
    elif not winner["manufacturer_current"]:
        review.append("manufacturer_lifecycle_unconfirmed")
    return dict(
        selected=winner["mpn"] if winner else None,
        reason=reason,
        requires_review=True,
        review_reasons=review,
        production_approved=False,
        procurement_verified=False,
        method="public_divider_half_cycle",
        parameters=dict(
            r8_ohm=R8,
            r11_ohm=R11,
            r_factors=list(R_FACTORS),
            source_ohm=list(SOURCES),
            load_ohm=list(LOADS),
            effective_factors=list(C_FACTORS),
            high_v=HIGH_V,
            low_v=0,
            frequency_hz=FREQUENCY,
            duty=0.5,
            t95_limit_ms=STEP_LIMIT_MS,
            ripple_limit_mv=RIPPLE_LIMIT_MV,
            gain_limits=[GAIN_MIN, GAIN_MAX],
            peak_limit_ma=PEAK_LIMIT_MA,
        ),
        corner_count=len(corners),
        estimated_gain=[round(min(gains), 12), round(max(gains), 12)],
        estimated_peak_ma_max=round(peak, 12),
        nominal_window_uf=[round(lower["lower_uf"], 12), round(upper["upper_uf"], 12)]
        if not static and lower["lower_uf"] <= upper["upper_uf"]
        else None,
        limiting_corners={"ripple": lower["limits"], "settling": upper["limits"]},
        ranking=ranking,
        order=[
            "all_gates",
            "minimize_worst_dynamic_fraction",
            "smaller_uf",
            "eligible_lifecycle",
            "manufacturer_current",
            "lexical_mpn",
        ],
    )
