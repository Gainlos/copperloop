"""Development witnesses. No participant depends on this module."""

from . import order


def high(x=119.15):
    return [
        order.coords(p)
        for p in [(116.15, 86.75), (x, 86.75), (x, 83.27 + 120.1625 - x), (120.1625, 83.27)]
    ]


def early(x=117.50):
    return [
        order.coords(p)
        for p in [(116.15, 86.25), (x, 86.25), (x, 83.27 + 118.3375 - x), (118.3375, 83.27)]
    ]


def low():
    return [
        order.coords(p)
        for p in [
            (116.15, 86.25),
            (117.77, 86.25),
            (118.52, 85.5),
            (119.04, 85.5),
            (119.04, 83.9725),
            (118.3375, 83.27),
        ]
    ]


def intervention(key):
    return ("minus", low()) if key in ("P03", "P04") else ("plus", high())
