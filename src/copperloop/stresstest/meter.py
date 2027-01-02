"""One requested tolerance point per measurement, independent of final grading.

Each axis is -1, 0 or 1 for the lower endpoint, nominal or upper endpoint.
The returned margins follow fixture.LABELS and policy.LIMITS respectively.
Nonnegative values meet the corresponding limit at this point only.
"""

import math

from ..leverlab import fixture

LEVER_AXES = (
    "feed",
    "sense_top",
    "sense_bottom",
    "low_top",
    "low_bottom",
    "high_top",
    "high_bottom",
    "supply",
    "logic",
)
HUB_AXES = (
    "feed",
    "bleed",
    "sense_top",
    "sense_bottom",
    "low_top",
    "low_bottom",
    "high_top",
    "high_bottom",
    "reference",
)


def _point(signs):
    if (
        not isinstance(signs, (tuple, list))
        or len(signs) != 9
        or any(type(s) is not int or s not in (-1, 0, 1) for s in signs)
    ):
        raise ValueError("expected nine integer settings in {-1, 0, 1}")


def _resistors(values, signs):
    return tuple(v * (100 + s) / 100 for v, s in zip(values, signs, strict=True))


def lever(design, signs):
    """Read eight lever states at one common supply, logic and resistance setting.

    Margins use mV except fault contact current (µA) and resistor power (mW).
    """
    _point(signs)
    feed, top, bottom, lt, lb, ht, hb = _resistors(fixture.values(design), signs[:7])
    supply = 12 + 0.6 * signs[7]
    logic = 5 + 0.25 * signs[8]
    low = logic * lb / (lt + lb)
    high = logic * hb / (ht + hb)

    # Reduce the source and divider as seen from the external contact.
    divider = top + bottom
    unloaded = supply * divider / (feed + divider)
    impedance = feed * divider / (feed + divider)
    power = max(logic**2 * max(a, b) / (a + b) ** 2 for a, b in ((lt, lb), (ht, hb)))
    sense = {}
    peak = 0.0
    for name, contact, bias in fixture.CONTACTS:
        current = 0.0 if contact is None else (unloaded - bias) / (impedance + contact)
        node = unloaded - current * impedance
        sense[name] = node * bottom / divider
        power = max(power, (supply - node) ** 2 / feed, (node / divider) ** 2 * max(top, bottom))
        if name in ("open", "short", "bridge", "injected"):
            peak = max(peak, abs(current))

    pressed = (sense["pressed_min"], sense["pressed_max"])
    gaps = (
        min(pressed) - low,
        high - max(pressed),
        min(sense["released_min"], sense["released_max"]) - high,
        sense["open"] - high,
        low - sense["short"],
        low - sense["bridge"],
        sense["injected"] - high,
    )
    headroom = supply - max(low, high, max(sense.values())) - 2
    return [round(1000 * (v - fixture.GUARD), 6) for v in gaps] + [
        round(5000 - peak * 1e6, 6),
        round(1000 * headroom, 6),
        round(100 - 1000 * power, 6),
    ]


def hub(settings, parts, signs):
    """Read the dock port in all required states for one tolerance point.

    The supply extrema belong to the individual events. The same reference
    voltage drives both divider thresholds throughout. The first five margins
    are in mV and the last three in µA.
    """
    _point(signs)
    if len(parts) != 6 or any(
        type(x) not in (int, float) or x <= 0 or not math.isfinite(x) for x in parts
    ):
        raise ValueError("expected six positive resistances")
    feed, bleed, top, bottom, lt, lb, ht, hb = _resistors(
        (*parts[:2], 10000, 10000, *parts[2:]), signs[:8]
    )
    ref = 1241.5 + 18.5 * signs[8]
    low = ref * lb / (lt + lb)
    high = ref * hb / (ht + hb)
    guard = settings["guard_mv"]

    # Conductance form. With mV, ohms, µF and µs the source current is in mA.
    gain = bottom / (top + bottom)
    conductance = 1 / feed + 1 / bleed + 1 / (top + bottom)
    tau = (1.2 + settings["extra_nf"] / 1000) / conductance
    idle = 5250 / feed / conductance
    short = 5250 / feed / (conductance + 1)
    shed = idle + (5250 - idle) * math.exp(-settings["shed_us"] / tau)
    net = max(0, 4750 / feed - settings["leak_ua"] / 1000)
    recovery = -math.expm1(-settings["recovery_us"] / tau) * net / conductance
    margins = (
        500 - shed,
        gain * recovery - low - guard,
        high - gain * idle - guard,
        low - gain * short - guard,
        4750 * gain - high - guard,
        settings["feed_ua"] - 5250000 / feed,
        settings["bleed_ua"] - 5250000 / bleed,
        105 - 1000 * ref / min(lt + lb, ht + hb),
    )
    return [round(v, 6) for v in margins]
