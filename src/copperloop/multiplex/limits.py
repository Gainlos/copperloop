"""Public fixture definitions. Resistances in kΩ, capacitance in pF, times in µs."""

from dataclasses import dataclass, replace
from math import isfinite

RESISTORS = tuple(
    m * 10**d
    for d in range(3)
    for m in (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82)
    if m * 10**d <= 2200
)
CAPS = (100, 150, 220, 330, 470)
SHAPES = ("shunt", "isolated")
GATES = ("span", "headroom", "gap", "fault", "legacy", "glitch", "settle")
ORDER = ("00", "01", "10", "11")
SUPPLY_V = (3.135, 3.465)
RES_SCALE = (0.99, 1.01)
CAP_SCALE = (0.95, 1.05)


@dataclass(frozen=True)
class Case:
    name: str = "balanced"
    driver: tuple = (0.08, 0.32)
    legacy_k: tuple = (95, 105)
    adc_k: tuple = (1000, 4700)
    adc_pf: tuple = (10, 40)
    min_high: float = 0.84
    max_high: float = 0.988
    decoded_gap: float = 0.225
    fault_ua: float = 55
    legacy_shift: float = 0.0045
    pulse_us: float = 1.8
    max_excursion: float = 0.18
    sample_us: float = 95
    residual: float = 0.002
    adc_error: float = 0.005


BALANCED = Case()
GUARDED = replace(BALANCED, name="headroom", adc_k=(4700, 10000), adc_pf=(20, 50), max_high=0.95)
FAULT = replace(BALANCED, name="fault", min_high=0.90, max_high=0.990, fault_ua=40)
IMPOSSIBLE = replace(FAULT, name="conflict", fault_ua=26)
PROFILES = (BALANCED, GUARDED, FAULT, IMPOSSIBLE)


def fixture(case, extra_pf=0):
    """Only named public profiles; an input may not replace any acceptance limit."""
    for profile in PROFILES:
        if case is profile or (type(case) is str and case == profile.name):
            break
    else:
        raise ValueError("profile")
    try:
        valid = (
            type(extra_pf) in (int, float)
            and extra_pf >= 0
            and isfinite(float(extra_pf) * max(profile.adc_k))
        )
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError("extra_capacitance")
    return profile


def validate(case, design, extra_pf=0):
    """Validate [shape, A_k, B_k, X_k, C_pf] and return the selected profile."""
    profile = fixture(case, extra_pf)
    if type(design) not in (tuple, list) or len(design) != 5:
        raise ValueError("design")
    shape, a, b, x, c = design
    if type(shape) is not str or shape not in SHAPES:
        raise ValueError("shape")
    if (
        any(type(r) is not int or r not in RESISTORS for r in (a, b, x))
        or type(c) is not int
        or c not in CAPS
    ):
        raise ValueError("parts")
    return profile
