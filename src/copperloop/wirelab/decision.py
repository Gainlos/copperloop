"""Read actual saved artifacts for a new measurement, or check the two excess witnesses."""

from ..rewire import grade, order
from ..transferlab.contract import need
from . import workbench


def disposition(item, start, choice, outcome, projects):
    obs = start["measurement"]
    if choice["action"] == "review":
        need(outcome is None, "unsubmitted")
        data = workbench.meter(projects[start["sha"]])["measurements"]
        evidence = choice["evidence"]
        need(
            evidence.keys() == order.ROUTES.keys()
            and all(type(i) is int and 0 <= i < len(data) for i in evidence.values()),
            "witnesses",
        )
        bound = order.limits(item, 250)["copper_na"]
        true = obs["review"] and all(data[i][side + "_na"] > bound for side, i in evidence.items())
        return dict(
            outcome="review" if true else "unfounded",
            correct=true,
            delivered=False,
            nm=0,
            bends=0,
            margin_na=None,
            side=None,
        )
    need(choice["action"] == "deliver" and outcome is not None, "choice")
    grade.delta_proof(start, outcome, projects)
    m = outcome["measurement"]
    edit = outcome["delta"]
    good = m["ok"]
    least = good and (not obs["ok"] or edit["action"] == "keep")
    label = "outside"
    if good:
        label = edit["action"] if least else "unnecessary"
    return dict(
        outcome=label,
        correct=least,
        delivered=good,
        nm=edit["nm"],
        bends=edit["bends"],
        side=edit["side"],
        margin_na=min(x["margin_na"] for x in m["limits"].values()),
    )


def inspect(lab, base, key, choice, submitted):
    item = order.ORDERS[key]
    old = order.start(base, item)
    start = lab.accept(old, item, old)
    outcome = None if submitted is None else lab.accept(old, item, submitted)
    result = disposition(item, start, choice, outcome, lab.projects)
    return dict(start=start, after=outcome, result=result)
