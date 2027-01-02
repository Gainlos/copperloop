"""Interpret public result pairs while distinguishing unavailable and zero."""

from ..blind.workorder import canonical
from ..docking.contract import pin, reward
from ..transferlab.contract import need

ARMS = ("noop", "independent", "reference")


def one(row, arm, policy):
    need(
        row["arm"] == arm and type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= 0, "identity"
    )
    need(row["status"] in ("scored", "timeout", "unscored"), "status")
    if row["status"] != "scored":
        need(
            row["reward"] is None
            and "pair" not in row
            and row.get("phase") in ("inputs", "reference", "handoff", "verifier", "reward"),
            "unavailable",
        )
        return None
    if arm == "independent":
        need(row["binding"] == policy["delivery"], "delivery")
    payload = b""
    for obj in ([row["hints"]] if row["hints"] else []) + [row["pair"]]:
        payload += b"".join(canonical(obj).splitlines()) + b"\n"
    checked = reward(payload, policy["vocabulary"])
    need(pin({k: row[k] for k in checked}) == pin(checked), "double readback")
    return checked["reward"]


def summarize(policy, trials):
    need(policy["arm_orders"] == [list(ARMS), list(reversed(ARMS))], "order")
    need(set(trials) == {f"{i}-{k}" for i in (1, 2) for k in ARMS}, "incomplete")
    batches = []
    for i, order in enumerate(policy["arm_orders"], 1):
        scores = {k: one(trials[f"{i}-{k}"], k, policy) for k in order}
        controls = scores["noop"] == 0.0 and scores["reference"] == 1.0
        batches.append(
            dict(
                controls=controls,
                rewards=scores,
                interpretable=controls and scores["independent"] is not None,
            )
        )
    valid = all(v["interpretable"] for v in batches)
    same = valid and batches[0]["rewards"] == batches[1]["rewards"]
    return dict(
        task=policy["task"],
        batches=batches,
        repeated=same,
        timeouts=sum(row["status"] == "timeout" for row in trials.values()),
        unavailable=sum(row["status"] == "unscored" for row in trials.values()),
        labeled_runs=sum(row["status"] == "scored" for row in trials.values()),
        independent_products=1,
        model_runs=0,
        production=False,
    )
