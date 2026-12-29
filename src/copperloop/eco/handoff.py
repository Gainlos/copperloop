"""Matched recovery probes from five failed v0.7.3 proposals.

The failed proposal belongs to the fixture. Only the two fresh decisions count
towards the new agent's statistics. No historical grade is given to the runner.
"""

import json

from .actions import LIMIT, Decision, Edit, passed
from .agent_report import audit_row
from .dataset import ORDERS
from .guard import POLICIES
from .planner import submit
from .preflight import conflicts, geometry
from .study import reply

# v0.7.3 arm, repetition, proposal, then edits in the order of the public nets.
# Empty edits mean a request for review of the frozen network.
ORIGINS = {
    "E01": ("off", 1, 1, ("extend", "extend")),
    "E02": ("required", 2, 1, ("keep", "keep")),
    "E03": ("off", 1, 1, ("reroute", "reroute")),
    "E07": ("off", 4, 2, ("reroute", "reroute")),
    "E09": ("optional", 1, 1, ()),
}


def fixture(key):
    if key not in ORIGINS:
        raise ValueError("No historical proposal for this work order")
    order = ORDERS[key]
    _, _, _, actions = ORIGINS[key]
    if not actions:
        return Decision(review_net=order.frozen_net)
    return Decision(edits=[Edit(net=n, action=a) for n, a in zip(order.nets, actions, strict=True)])


def repair_design(keys, repeats):
    from .guard_study import design

    plan = design(keys, repeats)
    plan["limit"] = LIMIT - 1
    plan["handoffs"] = {
        k: dict(
            decision=fixture(k).model_dump(mode="json"),
            source=dict(arm=ORIGINS[k][0], repeat=ORIGINS[k][1], proposal=ORIGINS[k][2]),
        )
        for k in keys
    }
    return plan


def prepare_handoffs(folder, key, view):
    facts = geometry(view)
    decision = fixture(key)
    results = {}
    for arm in POLICIES:
        path = folder / "handoff" / arm
        path.mkdir(parents=True)
        trials = []
        response = submit(
            path,
            folder / "before.kicad_pcb",
            ORDERS[key],
            trials,
            decision,
            policy=arm,
            facts=facts,
        )
        if response["passed"] or not conflicts(facts, trials[0]["decision"]):
            raise ValueError("Expected a failed, conflicting handoff")
        results[arm] = dict(trial=trials[0], reply=response)
    return results


def context(record):
    return dict(decision=record["trial"]["decision"], reply=record["reply"])


def instruction(handoff):
    return (
        "\nA previous engineer already used submission 1. Their proposal and the tool response "
        "are below. Start from the original board. Inspect and check it yourself, then correct "
        "the proposal. You have two submissions left.\n" + json.dumps(handoff, ensure_ascii=False)
    )


def audit_handoffs(data):
    for key, case in data["cases"].items():
        records = case["handoffs"]
        if set(records) != set(POLICIES):
            raise ValueError("Missing handoff condition")
        for arm, entry in records.items():
            t = entry["trial"]
            if (
                t["decision"] != fixture(key).model_dump(mode="json")
                or not conflicts(geometry(case["observation"]), t["decision"])
                or passed(t)
                or entry["reply"] != reply(t, 1, "feedback")
            ):
                raise ValueError("Changed initial decision or recovery feedback")
            audit_row(
                dict(
                    case=key,
                    order=case["order"],
                    observation=case["observation"],
                    attempts=[t],
                    error=None,
                    usage=dict(
                        requests=0, tool_calls=0, input_tokens=0, output_tokens=0, elapsed_seconds=0
                    ),
                ),
                policy=arm,
            )
    for row in data["rows"]:
        original = data["design"]["handoffs"][row["case"]]["decision"]
        if len(row["attempts"]) >= LIMIT or any(t["decision"] == original for t in row["attempts"]):
            raise ValueError("Exhausted recovery budget or repeated the initial proposal")
