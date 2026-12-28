"""Offline reconstruction of held-out decisions and paired outcomes."""

from collections import Counter
from statistics import mean

from selection_audit import verify

from copperloop.placement.ablation import SOURCES
from copperloop.placement.trade import TARGET

MODES = ("guarded", "adaptive", "full", "static", "single", "original")


def paired(rows, candidate, baseline):
    pairs = [(r["scores"][candidate], r["scores"][baseline]) for r in rows]
    return dict(
        gains=sum(a >= TARGET > b for a, b in pairs),
        losses=sum(b >= TARGET > a for a, b in pairs),
        delta=round(mean(a - b for a, b in pairs), 4) if pairs else None,
    )


def bucket(row):
    if not row["attempts"]:
        return "exhausted"
    first = row["attempts"][0]
    if first["fallback"]:
        return "rejected"
    return "baseline" if first["proposed"] == "full" else "accepted"


def summarize(rows):
    attempts = [a for r in rows for a in r["attempts"]]
    accepted = sum(a["policy"] != "full" for a in attempts)
    fallbacks = sum(a["fallback"] for a in attempts)
    boards = sorted({r["board"] for r in rows})
    modes = {}
    for mode in MODES:
        scores = [r["scores"][mode] for r in rows]
        rates = [
            mean(r["scores"][mode] >= TARGET for r in rows if r["board"] == board)
            for board in boards
        ]
        modes[mode] = dict(
            passed=sum(s >= TARGET for s in scores),
            mean=round(mean(scores), 4),
            board_macro_pct=round(100 * mean(rates), 3),
            **paired(rows, "guarded", mode),
        )
    first = {}
    for key in ("baseline", "accepted", "rejected", "exhausted"):
        group = [r for r in rows if bucket(r) == key]
        first[key] = dict(n=len(group), **paired(group, "adaptive", "full"))
    return dict(
        n=len(rows),
        modes=modes,
        retries=len(attempts),
        accepted=accepted,
        fallbacks=fallbacks,
        baseline=len(attempts) - accepted - fallbacks,
        acceptance_pct=round(100 * accepted / (accepted + fallbacks), 3)
        if accepted + fallbacks
        else None,
        reasons=dict(Counter(code for a in attempts for code in a["confidence"]["reasons"])),
        first_decision=first,
    )


def analyze(data, archive, tasks, bank, scores, controls):
    try:
        rows = data["rows"]
        verify(rows, archive, tasks, bank, adaptive_scores=scores)
        groups = {}
        for source in SOURCES:
            subset = [r for r in rows if r["source"] == source]
            groups[source] = summarize(subset)
            for b in bank:
                part = [r for r in subset if r["board"] == b]
                if part:
                    groups[f"{b}/{source}"] = summarize(part)
        if set(controls) != {"small_gain", "weak_support"}:
            raise ValueError("Missing single-check trials")
        for reason, group in controls.items():
            verify(group, archive, tasks, bank, reason, adaptive_scores=scores)
        return dict(groups=groups, controls={k: summarize(v) for k, v in controls.items()})
    except (KeyError, IndexError, TypeError, ArithmeticError, AttributeError) as exc:
        raise ValueError("Malformed confidence evidence") from exc
