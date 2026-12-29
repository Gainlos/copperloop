"""Vary the two fixture squares independently on the existing thermostat work order."""

from dataclasses import replace
from itertools import product

from .thermo import THERMO


def corner(slot, side):
    """Keep the positive-X, positive-Y courtyard corner fixed. Units are mm."""
    right, bottom = slot[2:]
    return (round(right - side, 6), round(bottom - side, 6), right, bottom)


def variant(a, b):
    slots = tuple(corner(s, d) for s, d in zip(THERMO.slots, (a, b), strict=True))
    return replace(THERMO, id=f"{THERMO.id}-{round(10 * a)}{round(10 * b)}", slots=slots)


LEVELS = (0.4, 0.8)
SIZES = {o.id: o for o in (variant(a, b) for a, b in product(LEVELS, repeat=2))}
