"""Enforce necessary conditions without proposing a routing solution."""

from .preflight import conflicts

POLICIES = ("facts", "intercept", "mask")
REJECTED = "geometry_rejected"


def action_space(facts):
    """Per-net domains derived only from the public facts. Routing order stays free."""
    nets = {}
    reviews = []
    for net in facts["nets"]:
        if not conflicts(facts, dict(review_net=net, edits=[])):
            reviews.append(net)
        nets[net] = [
            action
            for action in ("keep", "extend", "reroute")
            if not conflicts(facts, dict(review_net=None, edits=[dict(net=net, action=action)]))
        ]
    return dict(nets=nets, reviews=reviews)


def decision_schema(facts):
    """Restrict the model-facing MCP schema without enumerating full plans."""
    domain = action_space(facts)
    nets = domain["nets"]
    if domain["reviews"]:
        # A frozen, disconnected pad has no legal physical edit.
        return dict(
            type="object",
            additionalProperties=False,
            required=["review_net"],
            properties=dict(
                edits=dict(type="array", maxItems=0, items=dict(type="object")),
                review_net=dict(type="string", enum=domain["reviews"]),
            ),
        )
    if not all(nets.values()):
        raise ValueError("No admissible per-net action or review")
    edits = [
        dict(
            type="object",
            additionalProperties=False,
            required=["net", "action"],
            properties=dict(
                net=dict(type="string", enum=[net]), action=dict(type="string", enum=actions)
            ),
        )
        for net, actions in nets.items()
    ]
    return dict(
        type="object",
        additionalProperties=False,
        required=["edits"],
        properties=dict(
            edits=dict(
                type="array", minItems=len(nets), maxItems=len(nets), items=dict(anyOf=edits)
            ),
            review_net=dict(type="null"),
        ),
    )


def rejection(policy, facts, decision):
    """The same guard backs both policies even if a client ignores the schema."""
    if policy not in POLICIES:
        raise ValueError("Unknown ECO decision policy")
    issues = conflicts(facts, decision)
    if policy != "facts" and issues:
        return dict(decision=decision, grade=None, issue=REJECTED, conflicts=issues)
    return None


def rejection_reply(trial, remaining):
    return dict(
        passed=False,
        remaining=remaining,
        issue=REJECTED,
        conflicts=trial["conflicts"],
        executed=False,
        next_step=(
            "Revise the conflicting actions using the measured geometry and submit a new decision."
            if remaining
            else "Stop. No submissions remain."
        ),
    )
