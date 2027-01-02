"""Check measured voltage sequences against physical actions, never the planner's predictions."""

from ..transferlab.contract import need
from . import decoder as d


def grade(actions, table, measurements):
    """Even a static ghost is acceptable if the user's input can be recovered uniquely."""
    d.emit(table)
    need(len({tuple(keys) for keys in actions}) == len(actions), "duplicate_actions")
    valid = {}
    fails = []
    for run in measurements["runs"]:
        corner = run["corner"]
        for keys, row in zip(actions, run["patterns"], strict=True):
            need(row["action"] == list(keys), "action_order")
            bits = row["bits"]
            reason = None
            record = dict(corner=corner, keys=list(keys), bits=bits)
            if "?" in bits:
                reason = "gray_level"
            else:
                scan = int(bits, 2)
                valid.setdefault(scan, set()).add(tuple(keys))
                if table[scan] != d.mask(keys):
                    reason = "missing_key" if table[scan] == d.INVALID else "wrong_key"
                    record.update(output=table[scan])
            if reason:
                fails.append(dict(reason=reason, **record))
    ambiguous = [
        dict(scan=code, keys=list(map(list, sorted(keys))))
        for code, keys in sorted(valid.items())
        if len(keys) > 1
    ]
    # Firmware must not emit unrequested keys for unsupported digital patterns.
    stray = [i for i, n in enumerate(table) if i not in valid and n != d.INVALID]
    counts = {
        key: sum(f["reason"] == key for f in fails)
        for key in ("wrong_key", "missing_key", "gray_level")
    }
    if not measurements["converged"]:
        status = "unresolved"
    elif counts["gray_level"]:
        status = "gray_level"
    elif ambiguous:
        status = "collision"
    elif fails or stray:
        status = "decoder_failure"
    else:
        status = "pass"
    return dict(
        status=status,
        collisions=ambiguous,
        first=fails[0] if fails else None,
        errors=counts,
        rejected_required=len(fails),
        observations=len(actions) * len(measurements["runs"]),
        extra_scans=stray,
    )
