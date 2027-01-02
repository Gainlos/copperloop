"""Score complete cycles, then compare against a piecewise-exact inductor solution."""

from math import log
from statistics import fmean

from ..transferlab.contract import need
from . import deck


def periodic(vin, string, ctrl, shunt=0.5, scaled=False):
    factor = min(1, ctrl / 2.5)
    center = 0.1 * factor / shunt
    half = 0.02 * (factor if scaled else 1) / shunt
    a, b = center - half, center + half
    knee = string - 0.4
    on = vin - knee
    off = knee + 0.4
    r = 2 + 2.25 + shunt + 0.25
    s = 2 + 2.25 + shunt + 0.04
    need(0.5 <= ctrl <= 5.5 and a > 0 and on > r * b, "mode")
    rise = 330 / r * log((on - r * a) / (on - r * b))
    fall = 330 / s * log((off + s * b) / (off + s * a))
    integral = (on * rise - 330 * (b - a)) / r + (330 * (b - a) - off * fall) / s
    return (1000 * integral / (rise + fall), 1000 / (rise + fall), 2000 * half)


def n(x):
    return round(float(x), 6)


def analyze(row):
    key, rail, logic, lamp, mode, step = row["args"]
    need(len(row["phases"]) == len(deck.EVENTS), "schedule")
    failures = set()
    last = None
    measures = []
    for phase, (label, adapter, _, temp) in zip(row["phases"], deck.EVENTS, strict=True):
        expect = adapter == 1000
        need(phase["label"] == label and len(phase["cycles"]) >= 5, "cycle count")
        cycles = phase["cycles"]
        for j, (a, b, y, lo, hi) in enumerate(cycles):
            need(
                0.1 <= a < b < deck.DT
                and 0 < lo <= y <= hi < 1000
                and (j == 0 or a == cycles[j - 1][1]),
                "cycle shape",
            )
        steady = cycles[-5:]
        need(steady[0][0] >= deck.DT / 2, "steady")
        span = steady[-1][1] - steady[0][0]
        mean = sum((v[1] - v[0]) * v[2] for v in steady) / span
        khz = 5000 / span
        ripple = max(x[4] for x in steady) - min(x[3] for x in steady)
        # End of the first complete cycle after which all cycle means
        # remain within 1 mA of the eventual five-cycle weighted mean.
        idx = max((j + 1 for j, x in enumerate(cycles) if abs(x[2] - mean) > 1.0), default=0)
        settle = cycles[idx][1] if idx <= len(cycles) - 5 else None
        ctl = phase["ctrl"]
        need(0 <= ctl[1] - ctl[0] < 1e-3, "ctrl settling")
        predicted = periodic(
            rail, lamp, fmean(ctl), 1 if mode == "shunt" else 0.5, mode == "scaled"
        )
        if settle is None:
            failures.add("unstable")
        if phase["brake"][0] < 0.7 * logic if expect else phase["brake"][1] > 0.3 * logic:
            failures.add("decode")
        peak = max(abs(x) for x in phase["contact_ma"])
        if peak > 5:
            failures.add("contact")
        if not expect:
            if not 45 <= mean <= 55:
                failures.add("tail")
        elif temp == 25:
            if not 180 <= mean <= 220:
                failures.add("brake")
        else:
            if not mean < last:
                failures.add("derating")
            if temp == 90 and not 50 <= mean <= 100:
                failures.add("hot")
        if khz > 1000:
            failures.add("frequency")
        if phase["current_ma"][1] > 360:
            failures.add("peak")
        last = mean
        measures.append(
            dict(
                event=label,
                ma=n(mean),
                ripple=n(ripple),
                khz=n(khz),
                us=settle,
                contact=n(peak),
                ma_error=n(mean - predicted[0]),
                khz_error=n(khz - predicted[1]),
                ripple_error=n(ripple - predicted[2]),
            )
        )
    return dict(
        arm=key, variant=mode, lamp=lamp, rail=rail, events=measures, failures=sorted(failures)
    )


def span(values):
    return [min(values), max(values)]


def report(data):
    need([tuple(x["args"]) for x in data] == list(deck.sweep()), "sweep")
    scores = [analyze(x) for x in data]
    groups = {}
    for row in scores:
        k = row["arm"] if row["variant"] == "normal" else row["variant"]
        groups.setdefault(k, []).append(row)

    def stats(cases):
        points = [e for row in cases for e in row["events"]]
        labels = {e["event"] for e in points}
        return dict(
            passed=sum(not row["failures"] for row in cases),
            cases=len(cases),
            failures=sorted({f for row in cases for f in row["failures"]}),
            max_contact=max(e["contact"] for e in points),
            slowest=max((e["us"] for e in points if e["us"] is not None), default=None),
            events={k: span([e["ma"] for e in points if e["event"] == k]) for k in sorted(labels)},
            error={k: max(abs(e[k + "_error"]) for e in points) for k in ("ma", "khz", "ripple")},
            khz=span([e["khz"] for e in points]),
            ripple=span([e["ripple"] for e in points]),
        )

    delta = {}
    for variant in ("refine", "scaled"):
        by_lamp = {x["lamp"]: x for x in groups["joint"] if x["rail"] == 12}
        pairs = [
            (a, b)
            for case in groups[variant]
            for a, b in zip(by_lamp[case["lamp"]]["events"], case["events"], strict=True)
        ]
        delta[variant] = {
            k: n(max(abs(a[k] - b[k]) for a, b in pairs)) for k in ("ma", "ripple", "khz")
        }
    return dict(
        samples=sum(x["samples"] for x in data),
        cycles=sum(len(p["cycles"]) for x in data for p in x["phases"]),
        differences=delta,
        groups={k: stats(v) for k, v in groups.items()},
    )
