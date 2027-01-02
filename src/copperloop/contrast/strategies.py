"""Bounded, deterministic one-component edits for two public monitor circuits.

There is no candidate scoring here. Only the diagnosis arm reads a supplied
self-test. Slot order is a circuit convention, independent of list positions.
"""

from copy import deepcopy
from fractions import Fraction

from ..extension import schema
from ..studio import probe

_UPPER, _CAP, _LOWER = range(3)
_CATALOGS = (schema.RESISTORS, schema.CAPACITORS, schema.RESISTORS)
_SHORT = {"short_ma", "short_ctrl_gain"}
_PRIORITY = (
    "short_ma",
    "short_ctrl_gain",
    "ctrl_gain",
    "mon_gain",
    "mon_t95_ms",
    "mon_ripple_mv_pp",
)


def _slots(design):
    probe.validate(design)
    found = {}
    for index, part in enumerate(design["parts"]):
        nets = set(part["nets"])
        value = part["value"]
        if nets == {schema.MON} and value == "MON":
            continue
        if nets == {schema.INPUT, schema.MON} and value in schema.RESISTORS:
            role = _UPPER
        elif nets == {schema.MON, schema.GROUND}:
            role = _CAP if value in schema.CAPACITORS else _LOWER
        else:
            raise ValueError("unsupported_network")
        if role in found:
            raise ValueError("unsupported_network")
        found[role] = (index, _CATALOGS[role].index(value))
    if _UPPER not in found or _CAP not in found:
        raise ValueError("unsupported_network")
    return tuple(found[i] for i in range(len(found)))


def _neighbors(slots):
    for role, (_, current) in enumerate(slots):
        for target in (current - 1, current + 1):
            if 0 <= target < len(_CATALOGS[role]):
                yield role, target


def _copy_with(design, slots, role, target):
    updated = deepcopy(design)
    updated["parts"][slots[role][0]]["value"] = _CATALOGS[role][target]
    return updated


def variations(design: dict) -> list[dict]:
    """All adjacent values in upper R, C, lower R order. Decreases come first."""
    slots = _slots(design)
    return [_copy_with(design, slots, role, target) for role, target in _neighbors(slots)]


def _distance(slots, role, target):
    def units(index):
        # kOhm for resistors or nF for capacitors, avoiding rounded log distances.
        label = _CATALOGS[role][index]
        return 1000 if label in ("1M", "1u") else int(label[:-1])

    a, b = units(slots[role][1]), units(target)
    return Fraction(max(a, b), min(a, b)), role, target


def _diagnosis(report):
    if report is None:
        return "missing_report"
    if type(report) is not dict or report.get("status") not in (
        "issues",
        "clean",
        "incomplete",
        "unsupported",
    ):
        return "invalid_report"
    if report.get("status") == "unsupported" or report.get("errors"):
        return "unresolved"

    # The three study plans have the published thresholds and differ only
    # in the visible rows and gates. Do not treat withheld short tests as good.
    public = probe.standard()
    limits = public["limits"]
    reduced = {k: v for k, v in limits.items() if k not in _SHORT}
    selected = report.get("limits")
    rows = report.get("rows")
    if selected not in (limits, reduced) or type(rows) is not list or len(rows) not in (1, 9):
        return "invalid_report"
    remaining = public["conditions"]
    if len(rows) == 1:
        if selected != limits:
            return "invalid_report"
        remaining = [[100, 1, "nominal"]]
    failed = set()
    for row in rows:
        if type(row) is not dict or row.get("condition") not in remaining:
            return "invalid_report"
        remaining.remove(row["condition"])
        if row.get("unresolved") != []:
            return "unresolved"
        gates = row.get("failed")
        if type(gates) is not list or any(type(k) is not str or k not in selected for k in gates):
            return "invalid_report"
        failed.update(gates)
    if not failed:
        return "no_failure"
    if report["status"] != "issues" or report.get("checks_passed") is not False:
        return "invalid_report"
    return next((gate for gate in _PRIORITY if gate in failed), "unhandled_failure")


def choose(design: dict, strategy: str, report: dict | None = None) -> dict:
    """Select one edit or preserve the draft. Never inspect another proposal."""
    slots = _slots(design)
    if strategy == "keep":
        return dict(design=deepcopy(design), reason="keep")
    if strategy == "nearest":
        role, target = min(_neighbors(slots), key=lambda step: _distance(slots, *step))
        return dict(design=_copy_with(design, slots, role, target), reason="nearest")
    if strategy != "diagnose":
        raise ValueError("unknown_strategy")
    gate = _diagnosis(report)
    if gate not in _PRIORITY:
        return dict(design=deepcopy(design), reason=gate)
    if gate in _SHORT or gate == "ctrl_gain":
        role, direction = _UPPER, 1
    elif gate == "mon_gain":
        role, direction = (_LOWER, 1) if len(slots) == 3 else (_UPPER, -1)
    else:
        role, direction = _CAP, -1 if gate == "mon_t95_ms" else 1
    target = slots[role][1] + direction
    if not 0 <= target < len(_CATALOGS[role]):
        return dict(design=deepcopy(design), reason="boundary_" + gate)
    return dict(design=_copy_with(design, slots, role, target), reason="diagnose_" + gate)
