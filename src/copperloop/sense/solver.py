"""Analytical controls for a driven single-pole divider and an experimental load."""

import numpy as np

from ..functional.analysis import enumerate_options
from ..functional.spec import corners, si


def predictions(task, choices):
    """Linear finite-ramp response, including parallel receiver loading."""
    for corner, scale in corners(task):
        top, bottom, cap = [
            np.array([si(row[ref]) for row in choices]) * scale[ref] for ref in ("R1", "R2", "C2")
        ]
        for scene in task.scenarios:
            down = 1 / (1 / bottom + 1 / scene.load_ohm)
            gain = down / (top + down)
            tau = (top * gain) * cap * 1e6
            for check in scene.checks:
                if check.signal == "isupply":
                    assert scene.dc == scene.level
                    actual = scene.dc / (top + down)
                else:
                    assert not scene.width_us or check.us <= scene.width_us
                    memory = tau * np.expm1(1 / tau) * np.exp(-check.us / tau)
                    actual = gain * (scene.level + (scene.dc - scene.level) * memory)
                yield (scene.key, corner, check), actual


def margins(task, choices):
    dc = []
    nominal = []
    all_cases = []
    for (scene, corner, check), actual in predictions(task, choices):
        margin = np.minimum(actual - check.low, check.high - actual) / (check.high - check.low)
        all_cases.append(margin)
        if corner == "nominal":
            nominal.append(margin)
            if scene == "quiescent":
                dc.append(margin)
    return tuple(np.min(items, axis=0) for items in (dc, nominal, all_cases))


def solve(task, arm):
    if arm == "unchanged":
        return task.initial
    choices = enumerate_options(task)
    dc, nominal, robust = margins(task, choices)
    if arm in ("dc", "nominal"):
        metric = dc if arm == "dc" else nominal

        def rank(i):
            return (
                metric[i] < 0,
                sum(choices[i][ref] != t for ref, t in task.initial.items()),
                -metric[i],
                i,
            )

        return choices[min(range(len(choices)), key=rank)]
    if arm not in ("robust", "alternate"):
        raise ValueError("Unknown sense control")
    return choices[int(np.argsort(-robust, kind="stable")[int(arm == "alternate")])]
