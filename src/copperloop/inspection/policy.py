"""Deterministic public client. No private board record, source map or verifier access."""

import math
from types import SimpleNamespace

from ..corpus.networks import parse_value
from ..functional.spec import Check, Part, Scenario, Task
from ..receivers.solver import solve


def _label(info, stock):
    value = parse_value(info["kind"], info["value"])
    if value is None:
        raise ValueError("Unknown part unit")
    (label,) = [name for name, si in stock.items() if math.isclose(si, value, rel_tol=1e-14)]
    return label


async def discover(public, call):
    """Build the solver's roles by matching observed part endpoints to each bench port."""
    dynamic = "shunt_C" in public["stock_si"]
    branches = []
    parts = []
    for index, port in enumerate(public["ports"], 1):
        response = await call("connections", dict(reference=port["reference"], pin=port["pin"]))
        if response.get("next") is not None:
            raise ValueError("This control requires one terminal page")
        found = {}
        output = "OUT" if dynamic else f"OUT{index}"
        for entry in response["terminals"]:
            kind = entry["kind"]
            if kind not in ("R", "C") or (not dynamic and kind == "C"):
                continue
            ref = entry["reference"]
            data = await call("component", dict(reference=ref))
            pins = {p["net"] for p in data["pins"]}
            if len(pins) != 2 or response["net"] not in pins:
                raise ValueError("Ambiguous passive")
            if port["driven_net"] in pins and kind == "R":
                role = "series_R"
                a, b = ("VIN", output) if dynamic else (output, "VIN")
            elif "GND" in pins:
                role = "shunt_" + kind
                a, b = output, "GND"
            else:
                raise ValueError("Unmodeled passive network")
            if role in found:
                raise ValueError("Repeated role")
            offered = public["stock_si"][role]
            found[role] = Part(ref, a, b, tuple(offered), _label(data, offered))
        branches.append(SimpleNamespace(series=found["series_R"].ref, shunt=found["shunt_R"].ref))
        parts.extend([found["series_R"], found["shunt_R"]])
        if dynamic:
            parts.append(found["shunt_C"])
    scenes = tuple(
        Scenario(**{**row, "checks": tuple(Check(**c) for c in row["checks"])})
        for row in public["scenarios"]
    )
    return SimpleNamespace(
        circuit=Task(public["case"], public["brief"], tuple(parts), scenes),
        branches=branches,
        dynamic=dynamic,
        max_labels=public["max_distinct_final_labels"],
    )


async def run(policy, public, call, *, replay=None):
    if policy == "replay":
        if replay is None:
            raise ValueError("Replay control requires a known answer")
        await call("submit_changes", dict(changes=replay))
        return
    board = await discover(public, call)
    action = "joint" if policy == "inspect" else "local"
    changes = solve(board, action)
    result = await call("submit_changes", dict(changes=changes))
    if policy == "repair" and result.get("passed") is False and result.get("gates"):
        failed = {name for name, ok in result["gates"].items() if not ok}
        if failed.intersection({"voltage", "current", "part_variety"}):
            await call("submit_changes", dict(changes=solve(board, "joint")))
