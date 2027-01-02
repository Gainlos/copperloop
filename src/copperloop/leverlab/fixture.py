"""Data-only definitions of the public lever interface and local development limits."""

from itertools import product

TASK = "vp-aux-v0.1-design"
ZIP = "0383533cd812eb9800ed6677898f1a4e25779a730bce6508450b91d8e0327134"
CONTEXT = "6b19625e857ee82ad214dfef4c442ad26ab3bcf31427831751a152656c417cdc"
PARTS = {
    1600: "CRCW06031K60FKEAHP",
    2230: "TNPW06032K23BEEA",
    4930: "TNPW06034K93BEEA",
    6040: "CRCW06036K04FKED",
    10700: "RC0603FR-0710K7L",
    11500: "CRCW060311K5FKEAHP",
    19100: "CRCW060319K1FKEA",
    22000: "RC0603FR-0722KL",
    43200: "RC0603FR-0743K2L",
    51000: "RC0603FR-0751KL",
    82000: "CRCW060382K0FKEAHP",
}
FEED = (1600, 2230, 4930, 6040, 10700, 11500, 19100, 22000)
DIVIDER = (6040, 10700, 11500, 19100, 22000, 43200, 51000, 82000)
DOMAINS = (FEED, DIVIDER, DIVIDER)
CONTACTS = (
    ("pressed_min", 950, 0),
    ("pressed_max", 1050, 0),
    ("released_min", 4465, 0),
    ("released_max", 4935, 0),
    ("open", None, 0),
    ("short", 0, 0),
    ("bridge", 10, 0),
    ("injected", 100, 12),
)
SUPPLY = (11.4, 12.6)
RAIL = (4.75, 5.25)
LABELS = (
    "pressed_low",
    "pressed_high",
    "released",
    "open",
    "short",
    "bridge",
    "injected",
    "contact",
    "common",
    "power",
)
GUARD = 0.015
# Fixed before computing coverage. Includes two noncompliant low feed resistances.
PROBES = (
    (1600, 51000, 10700),
    (2230, 22000, 6040),
    (4930, 51000, 10700),
    (6040, 51000, 11500),
    (22000, 6040, 82000),
)


def values(design):
    a, b, c = design
    if a not in FEED or b not in DIVIDER or c not in DIVIDER:
        raise ValueError("inventory")
    return (a, 11500, 11500, b, 6040, c, 6040)


def corners(design):
    nominal = values(design)
    for row in product((0.99, 1.01), repeat=7):
        resistors = tuple(r * t for r, t in zip(nominal, row, strict=True))
        for _, adapter, external in CONTACTS:
            yield resistors, adapter, external
