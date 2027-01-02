"""Separate added physical contacts from preserved schematic-only power references."""

from collections import Counter

from ..concordance import grounded
from ..secondread import judge as base
from ..secondread.judge import verify


def new_contacts(old, new):
    before = Counter(old)
    after = Counter(new)
    verify(before <= after, "ground_removed")
    extra = after - before
    verify(
        not extra.keys() & before.keys() and all(n == 1 for n in extra.values()), "ground_overlap"
    )
    return list(extra)


def verify_schematic(old, new, rename, legacy, newparts):
    prev, existing, _, previous_power = grounded._project(old)
    curr, grounds, ordinary, current_power = grounded._project(new)
    verify(previous_power == current_power, "other_power_changed")
    added = new_contacts(existing, grounds)
    grounded._contacts(new, added, ordinary, legacy, newparts)
    base.verify_schematic(prev, curr, rename, legacy, newparts)


def _check(before, after, paths, job):
    a, b = (base.board_index(base.tree(d[paths["pcb"]], "kicad_pcb"))[0] for d in (before, after))
    nets, rename, extra = base.old_parts(a, b)
    sources = base.anchors(job, a, nets)
    parts, _ = base.new_parts(
        extra, base.bill(after["monitor-bom.csv"]), sources, set(nets.values())
    )
    old, new = (base.tree(d[paths["schematic"]], "kicad_sch") for d in (before, after))
    verify_schematic(old, new, rename, [f for f in b if f not in extra], parts)


def judge(before, after, paths, job):
    """Preserve all other outcomes and the original tri-state result format."""
    result = base.judge(before, after, paths, job)
    checks, issues = result["checks"], result["issues"]
    if "schematic" not in checks:
        return result
    # Frozen run() appends one issue per non-True check in insertion order.
    failed = [k for k, v in checks.items() if v is not True]
    if len(issues) != len(failed):
        raise RuntimeError("unexpected second reader issue format")
    reasons = dict(zip(failed, issues, strict=True))
    reasons.pop("schematic", None)
    try:
        _check(before, after, paths, job)
    except (base.Uncertain, base.Rejected) as exc:
        checks["schematic"] = False if isinstance(exc, base.Rejected) else None
        reasons["schematic"] = str(exc)
    except Exception:  # noqa: BLE001 - an unknown parser result cannot certify the delivery.
        checks["schematic"] = None
        reasons["schematic"] = "unsupported_ground_schematic"
    else:
        checks["schematic"] = True
    result["issues"] = [reasons[k] for k in checks if k in reasons]
    status = (
        "fail" if False in checks.values() else "unresolved" if None in checks.values() else "pass"
    )
    result["status"] = status
    result["passed"] = {"pass": True, "fail": False, "unresolved": None}[status]
    result["limits"].append(
        "Embedded global GND only. New ground endpoints require direct schematic contact."
    )
    return result
