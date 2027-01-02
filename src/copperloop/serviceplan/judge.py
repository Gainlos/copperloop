"""Decision and handoff evidence. Recompute measurements independently."""

from ..docking.contract import pin
from ..servicebench import evidence, policy, referee
from ..transferlab.contract import need


def inspect(record, decision, ledger):
    for call in ledger:
        if call["name"] in ("measure", "preview"):
            choice = policy.apply(call["args"].get("parts", {}))
            independent = referee.scalar(record["settings"], choice)
            observed = call["reply"]["margins"]
            need(
                set(observed) == set(policy.LIMITS)
                and all(
                    abs(observed[k] - v) <= 1.01e-6 and (observed[k] < 0) == (v < 0)
                    for k, v in zip(policy.LIMITS, independent, strict=True)
                ),
                "measurement",
            )
    return referee.grade(record, decision)


def project(submitted, source, decision):
    need(
        "parts" in decision and pin(evidence.examine(submitted, source)) == pin(decision["parts"]),
        "bill",
    )
