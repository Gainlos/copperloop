"""Binary edge acceptance and a separate diagnostic alignment of failed responses."""

import math
from collections import Counter
from functools import cache

from . import cpu
from .spec import END, HIGH, LOADS, LOW, PERIOD, PHASES, REFERENCE, TRACES
from .waveform import TICKS


def adc(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Non-finite or missing analog sample")
    return math.floor(min(1.0, max(0.0, value / REFERENCE)) * 1023 + 0.5)


def classify(targets, edges):
    """Exactly one transition per public window. Align failures only for reporting."""
    correct = len(targets) == len(edges) and all(
        bit == (1 - i % 2) and LOW <= t - target <= HIGH
        for i, (target, (t, bit)) in enumerate(zip(targets, edges, strict=False))
    )
    if correct:
        return [], min(
            (
                min(t - origin - LOW, origin + HIGH - t)
                for origin, (t, _) in zip(targets, edges, strict=True)
            ),
            default=None,
        )

    @cache
    def align(i, j):
        if i == len(targets) and j == len(edges):
            return 0, 0, []
        choices = []
        if i < len(targets):
            cost, distance, tail = align(i + 1, j)
            choices.append(
                (
                    cost + 2,
                    distance,
                    [dict(reason="missing", input_us=targets[i], target=1 - i % 2), *tail],
                )
            )
        if j < len(edges):
            t, bit = edges[j]
            cost, distance, tail = align(i, j + 1)
            choices.append(
                (cost + 2, distance, [dict(reason="extra", output_us=t, actual=bit), *tail])
            )
            if i < len(targets) and bit == 1 - i % 2:
                delta = t - targets[i]
                gap = max(LOW - delta, delta - HIGH, 0)
                if gap <= HIGH:
                    cost, distance, tail = align(i + 1, j + 1)
                    if gap:
                        tail = [
                            dict(
                                reason="early" if delta < LOW else "late",
                                input_us=targets[i],
                                output_us=t,
                                actual=bit,
                                latency_us=delta,
                            ),
                            *tail,
                        ]
                    choices.append((cost + int(bool(gap)), distance + gap, tail))
        return min(choices, key=lambda choice: choice[:2])

    issues = align(0, 0)[2]
    if not issues:
        raise ValueError("Inconsistent edge accounting")
    return issues, None


def execute(program, task, data, *, reference=None):
    from ..functional.spec import corners

    if set(data) != {tr.name for tr in TRACES}:
        raise ValueError("Stimulus coverage")
    events = []
    reasons = Counter()
    failures = Counter()
    steps = 0
    max_steps = 0
    margins = []
    channels = [(load, label) for load in LOADS for label, _ in corners(task)]
    for tr in TRACES:
        for (load, corner), volts in zip(channels, data[tr.name], strict=True):
            counts = {t: adc(v) for t, v in zip(TICKS, volts, strict=True)}
            for phase in PHASES:
                state = 0
                observed = []
                evidence = []
                for tick in range(phase, END, PERIOD):
                    count = counts[tick]
                    new, n = cpu.step(program, count, state)
                    if reference and new != reference(count, state):
                        raise ValueError("Instruction replay disagrees with control specification")
                    if (new ^ state) & 1:
                        observed.append((tick, new & 1))
                    evidence.append([count, new, n])
                    steps += n
                    max_steps = max(max_steps, n)
                    state = new
                issues, margin = classify(tr.valid_edges_us, observed)
                reasons.update(e["reason"] for e in issues)
                if issues:
                    failures[tr.name] += 1
                if margin is not None:
                    margins.append(margin)
                events.append(
                    dict(
                        episode=tr.name,
                        load=load,
                        corner=corner,
                        phase_us=phase,
                        transitions=[list(row) for row in observed],
                        issues=issues,
                        ticks=evidence,
                    )
                )
    first = next(
        ({k: v for k, v in e.items() if k != "ticks"} for e in events if e["issues"]), None
    )
    return dict(
        passed=not reasons,
        episodes=len(events),
        failed_episodes=failures.total(),
        failures_by_stimulus=dict(failures),
        edge_issues=dict(reasons),
        first_divergence=first,
        ticks=sum(len(e["ticks"]) for e in events),
        total_instructions=steps,
        max_instructions=max_steps,
        minimum_timing_margin_us=min(margins) if margins and not reasons else None,
    ), events
