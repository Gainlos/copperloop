"""A bounded load step before regulation responds, and a separate conversion budget."""

from itertools import product

from ..transferlab.contract import need
from . import timing

VOLT = (3650, 3850, 4200)
CABLE = (200, 550)
TEMP = (25, 65)
FRACTION = (25, 50, 100)
DELAY = (5, 10, 20)
SWINGS = ((25, 250), (250, 25))
SCALE = (3135, 3465)
CAP_UF = 67
ESR_MOHM = 5
INPUT_MOHM = 20
LEADS_MOHM = 50
CIRCUIT_MA = 2
DROP_MV = 215
SLEW_NS = 2


def tolerance(temp):
    return 1.01 * (1 + 0.000075 * (temp - 25)) - 1


def resistance(temp, up):
    return 200 * (1 + tolerance(temp) * (1 if up else -1))


def initial(source, cable, up):
    return min(
        3300 * (0.99 if up else 1.01),
        source - (250 + CIRCUIT_MA) * (cable + INPUT_MOHM) / 1000 - DROP_MV,
    )


def crossing(source, cable, temp, old, new, fraction, delay):
    need(
        source in VOLT
        and cable in CABLE
        and temp in TEMP
        and (old, new) in SWINGS
        and fraction in FRACTION
        and delay in DELAY,
        "outside_sweep",
    )
    up = new > old
    start = initial(source, cable, up)
    shunt = resistance(temp, up)
    # mA * milliohms / 1000 => mV. mA * microseconds / microfarads => mV.
    base = start - new * (shunt + LEADS_MOHM) / 1000 - (new - old) * ESR_MOHM / 1000
    slope = (new - old) / (CAP_UF * fraction / 100)
    endpoint = base - slope * delay
    allowance = (base - SCALE[0 if up else 1]) / slope
    return dict(
        source_mv=source,
        cable_mohm=cable,
        temp_c=temp,
        old_ma=old,
        new_ma=new,
        effective_pct=fraction,
        delay_us=delay,
        initial_mv=round(start, 6),
        end_mv=round(endpoint, 6),
        limit_us=round(allowance, 6),
        within=SCALE[0] <= endpoint <= SCALE[1],
    )


def grid():
    return [
        crossing(v, r, t, a, b, f, d)
        for v, r, t, (a, b), f, d in product(VOLT, CABLE, TEMP, SWINGS, FRACTION, DELAY)
    ]


def margin():
    rows = []
    for temp, current, extra in product(TEMP, (25, 250), range(5)):
        # Conservative additive error cap. Exceeding the criterion loses the guarantee.
        bound = current * 1000 * tolerance(temp) + (extra + 0.5) * 625
        rows.append(
            dict(
                temp_c=temp,
                current_ma=current,
                extra_codes=extra,
                worst_ua=round(bound, 3),
                sufficient=bound <= 5000,
            )
        )
    return rows


def clock():
    cases = []
    for t, lower in product((0, 2300, 2350, 2400), (0, -0.1)):
        r = timing.assess(t, (lower, 0.1))
        cases.append(
            dict(
                stable_us=t,
                slow_percent=round(lower * 100),
                threshold_us=round(float(r["threshold_us"]), 6),
                margin_us=round(float(r["margin_us"]), 6),
                guaranteed=r["guaranteed"],
            )
        )
    threshold = timing.assess(0, (0, 0))["threshold_us"]
    sweep = {str(k): timing.sweep(threshold + 1, (0, 0), k)["missed_phases"] for k in (128, 1024)}
    for c in range(-2048, 2048):
        need(timing.microamps((c << 4) & 65535) == 625 * c, "signed_decode")
    return dict(cases=cases, words=4096, missed_phases_1us=sweep)
