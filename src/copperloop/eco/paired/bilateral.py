"""Allow rigid translations only when both movers hit fixed neighbours."""

from . import translate


def involved(view, history):
    if not history or history[-1][1]["stage"] != "placement":
        return []
    pairs = translate.collisions(view, history[-1][1]["problems"])
    return sorted({mover for mover, _ in pairs})


def move(view, batch, history):
    if len(involved(view, history)) == 2:
        return translate.compact(view, batch, history)
    return None
