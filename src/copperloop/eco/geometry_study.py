"""Three policies for the same read-only MCP tool on static board observations."""

from .actions import LIMIT
from .preflight import geometry
from .study import COMMON

PROTOCOL = "eco-preflight-0.7.3"
ARMS = ("off", "optional", "required")
GUIDE = """
After inspect_eco you {policy} call check_eco_geometry once before submitting your decision.
This read-only tool measures contact of the moved pad with original copper, checks whether
the terminal can extend straight along its existing direction and identifies locked copper.
It does not run routing, fill or DRC. Its results apply to every attempt on this work order.
This tool does not consume a submission. Make only one tool call at a time."""


def options(arm):
    if arm not in ARMS:
        raise ValueError("Unexpected preflight policy")
    extra = "" if arm == "off" else GUIDE.format(policy="may" if arm == "optional" else "must")
    return dict(preflight=arm, diagnostics=True, instructions=COMMON + extra)


def design(keys, repeats):
    return dict(
        cases=keys,
        repeats=repeats,
        arms=list(ARMS),
        limit=LIMIT,
        policies={arm: options(arm) for arm in ARMS},
    )


def collect(trace, view, arm, attempts):
    """Record the exact tool return and number of earlier measured submissions."""
    checks = []
    completed = 0
    for e in trace:
        if e.get("outcome") != "success":
            continue
        value = e["result"]
        if e["tool"] == "check_eco_geometry" and "nets" in value:
            if value != geometry(view):
                raise ValueError("Unexpected preflight reply")
            checks.append(dict(after=completed, facts=value))
        if e["tool"] == "submit_eco" and "passed" in value:
            completed += 1
    if completed != len(attempts):
        raise ValueError("Unmatched submissions")
    validate_checks(arm, checks, view, attempts)
    return checks


def validate_checks(arm, checks, view, attempts):
    if not isinstance(checks, list) or len(checks) > 1 or (arm == "off" and checks):
        raise ValueError("Unauthorized or repeated geometry check")
    if arm == "required" and attempts and not checks:
        raise ValueError("Submitted without required preflight")
    if checks:
        index = checks[0]["after"]
        if (
            type(index) is not int
            or not 0 <= index <= len(attempts)
            or index >= LIMIT
            or (arm == "required" and index != 0)
            or (index and (attempts[index - 1]["grade"] or {}).get("passed"))
            or checks[0]["facts"] != geometry(view)
        ):
            raise ValueError("Preflight timing or facts inconsistent with the work order")
