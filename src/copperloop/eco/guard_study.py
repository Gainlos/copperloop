"""A common fact-only prompt and budget across three enforcement policies."""

from .actions import LIMIT
from .geometry_study import options as preflight_options
from .guard import POLICIES

PROTOCOL = "eco-guard-0.7.4"
ARMS = POLICIES


def options(arm):
    if arm not in ARMS:
        raise ValueError("Unexpected ECO guard policy")
    return dict(**preflight_options("required"), policy=arm)


def design(keys, repeats):
    return dict(
        cases=keys,
        repeats=repeats,
        arms=list(ARMS),
        limit=LIMIT,
        blocked_cost=1,
        policies={arm: options(arm) for arm in ARMS},
    )
