"""One-axis fixture changes around the asymmetric thermostat condition."""

from dataclasses import replace

from .sizes import SIZES

BASE = SIZES["E14-48"]


def adjust(index, axis):
    """Move a single minimum boundary, keeping both positive corners fixed."""
    slots = list(BASE.slots)
    slot = list(slots[index])
    slot[axis] = round(slot[axis + 2] - 0.6, 6)
    slots[index] = tuple(slot)
    return replace(BASE, id=f"{BASE.id}-{'AB'[index]}{'XY'[axis]}", slots=tuple(slots))


ASPECTS = {o.id: o for i in range(2) for o in (adjust(i, 0), adjust(i, 1))}
