"""Four known size combinations and four unmeasured combinations, on one PCB."""

from .sizes import LEVELS, SIZES, variant

MIDPOINTS = {o.id: o for side in LEVELS for o in (variant(side, 0.6), variant(0.6, side))}
CROSS = SIZES | MIDPOINTS
