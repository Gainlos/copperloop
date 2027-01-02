"""Exact, conditional timing model for a continuously integrating converter.

The supplied t_us must be a time after which the input remains stable.
For one run the rate is constant at 3300 * (1 + error) samples/second.
The caller supplies a closed relative-error interval, e.g. (-0.01, 0.02).
Neither this example nor any clock tolerance is inferred from hardware.
Windows abut without gaps. A result appears at the end of its window.
No host polling, readout delay, startup delay or filter latency is modeled.
"""

from decimal import Decimal
from fractions import Fraction

SPS = 3300
DEADLINE_US = 3000


def _number(value):
    if type(value) not in (int, float, Fraction, Decimal):
        raise ValueError("expected a finite number")
    try:
        # Interpret a decimal float by its shortest decimal representation.
        return Fraction(str(value)) if type(value) is float else Fraction(value)
    except (ValueError, OverflowError):
        raise ValueError("expected a finite number") from None


def _period(error):
    if error <= -1:
        raise ValueError("sample rate must be positive")
    return Fraction(1_000_000, SPS) / (1 + error)


def _settings(t_us, rate_error, start_inclusive, deadline_inclusive):
    t = _number(t_us)
    if t < 0:
        raise ValueError("negative stabilization time")
    if type(start_inclusive) is not bool or type(deadline_inclusive) is not bool:
        raise ValueError("boundary flags must be boolean")
    if type(rate_error) not in (tuple, list) or len(rate_error) != 2:
        raise ValueError("provide a lower and upper relative rate error")
    slow, fast = map(_number, rate_error)
    if slow > fast:
        raise ValueError("reversed rate interval")
    return t, _period(slow), _period(fast)


def assess(t_us, rate_error, *, start_inclusive=True, deadline_inclusive=True):
    """Bound the first fully stable result over all phases and allowed rates.

    At period T the wait until the first valid start belongs to [0,T) for
    start >= t, or (0,T] for start > t. Add one full period of integration.
    The supremum is t + 2*T_max, attained only in the latter case.
    """
    t, longest, shortest = _settings(t_us, rate_error, start_inclusive, deadline_inclusive)
    sup = t + 2 * longest
    margin = DEADLINE_US - sup
    attained = not start_inclusive
    return dict(
        min_period_us=shortest,
        max_period_us=longest,
        supremum_us=sup,
        attained=attained,
        threshold_us=DEADLINE_US - 2 * longest,
        margin_us=margin,
        guaranteed=margin > 0 or (margin == 0 and (deadline_inclusive or not attained)),
    )


def sweep(t_us, rate_error, steps, *, start_inclusive=True, deadline_inclusive=True):
    """Enumerate equally spaced phases at the slowest rate, anchored at t_us.

    The alignment case is always sampled. With inclusive starts the largest
    sampled result misses the supremum by exactly T / steps. Otherwise the
    aligned case attains it. A finite sweep alone cannot prove a guarantee.
    """
    t, period, _ = _settings(t_us, rate_error, start_inclusive, deadline_inclusive)
    if type(steps) is not int or not 1 <= steps <= 100_000:
        raise ValueError("expected an integer phase count in 1..100000")
    spacing = period / steps
    anchor = t % period
    latest = worst_phase = None
    misses = 0
    for i in range(steps):
        phase = (anchor + i * spacing) % period
        # Find the conversion boundary at or immediately before t on this
        # absolute clock. Advance if it does not qualify as a stable start.
        cycle = (t - phase) // period
        start = phase + cycle * period
        if start < t or (start == t and not start_inclusive):
            start += period
        end = start + period
        if latest is None or end > latest:
            latest = end
            worst_phase = phase
        if end > DEADLINE_US or (end == DEADLINE_US and not deadline_inclusive):
            misses += 1
    return dict(
        steps=steps,
        spacing_us=spacing,
        latest_us=latest,
        worst_phase_us=worst_phase,
        margin_us=DEADLINE_US - latest,
        missed_phases=misses,
    )


def microamps(word: int) -> int:
    """Unsigned 16-bit register containing a left-aligned signed 12-bit code.

    AIN0 minus AIN1, positive polarity. The nominal shunt is 0.2 ohm and the
    bipolar range is +/-0.256 V. Result is a signed integer in microamperes.
    """
    if type(word) is not int or not 0 <= word <= 0xFFFF or word & 0xF:
        raise ValueError("expected a 16-bit word with four zero padding bits")
    code = word >> 4
    if code & 0x800:
        code -= 0x1000
    # 256000 microvolts / 2048 codes / (1/5 ohm) = 625 microamps per code.
    return code * 625
