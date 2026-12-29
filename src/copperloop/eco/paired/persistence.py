"""Escape a one-sided contact only after a different offset repeats both symptoms."""

from . import bilateral, translate


def evidence(view, history):
    """A repeated envelope overlap and clearance tuple identify a stalled mover."""
    if len(history) < 2:
        return []
    (before, first), (after, last) = history[-2:]
    if first["stage"] != "placement" or last["stage"] != "placement" or not last["remaining"]:
        return []
    movers = bilateral.involved(view, history)
    if len(movers) != 1:
        return []
    mover = movers[0]
    side = "ab"[[row[0] for row in view["order"]["start"]].index(mover)]
    if before[side] == after[side]:
        return []

    def symptoms(reply):
        issues = reply["problems"]
        return {
            (m, fixed, kind, net)
            for m, fixed in translate.collisions(view, issues)
            for ref, kind, net in issues.get("pad_clearance", [])
            if m == mover == ref and net
        }

    return [list(t) for t in sorted(symptoms(first) & symptoms(last))]


def escape(view, batch, history):
    if evidence(view, history):
        return translate.compact(view, batch, history)
    return None
