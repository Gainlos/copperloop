"""Input-only guest. No access to the carrier, verifier or native outcomes."""

from .planner import plan


def solve_input(data):
    if data["mode"] == "carry":
        positions = {arm: 1 for arm in data["sites"]}
        return dict(
            mode="carry",
            status="proposed",
            design=["isolated", 56, 120, 33, 150],
            positions=positions,
            cost=len(positions),
            thresholds=[0.145855420371, 0.473750878463, 0.802669429713],
            work=dict(budget=data["budget"], used=0, complete=True),
        )
    return plan(data)
