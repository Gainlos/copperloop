"""Window-level scoring. Decouple numerical diagnostics from the product gates."""

from statistics import fmean

from ..transferlab.contract import need
from . import circuit as c


def rnd(x):
    return round(float(x), 7)


def assess(row):
    case = row["case"]
    step, mode = row["parameters"][:2]
    need(row["parameters"] == c.params(case, step, mode), "inputs")
    w = row["windows"]
    need(len(w) == 225, "duration")
    for k, line in enumerate(w):
        need(len(line) == 29 and line[:3] == [100 * k, 100 * k + 100, 100000 // step], "time")
        need(
            all(
                line[i] <= line[i + 1] + 1e-9 and line[i + 1] <= line[i + 2] + 1e-9
                for i in range(5, 29, 3)
            ),
            "bounds",
        )
    tail = w[10:20]
    hold = w[220:]
    stable = tail + hold
    body = w[10:]
    minimum = min(x[5] for x in stable)
    maximum = max(x[7] for x in stable)
    auxlo = min(x[8] for x in stable)
    auxhi = max(x[10] for x in stable)
    tail_i = fmean(x[12] for x in tail)
    brake_i = fmean(x[12] for x in hold)
    worst_ldo = max(x[21] for x in body)
    peak = max(x[16] for x in body)
    t_on, limited, rmin, ravg, rmax, residual = row["diagnostics"]
    need(50 <= t_on <= 10000 and rmin <= ravg <= rmax and min(x[3] for x in body) > 0, "switching")
    failed = []
    if minimum < 11.4 or maximum > 12.6:
        failed.append("12V")
    if auxlo < 4.75 or auxhi > 5.25:
        failed.append("5V")
    if min(x[8] for x in body) < 4.5 or max(x[10] for x in body) > 5.5:
        failed.append("transition")
    if not 0.045 <= tail_i <= 0.055:
        failed.append("tail")
    if not 0.18 <= brake_i <= 0.22:
        failed.append("brake")
    if limited or peak > 1.25:
        failed.append("current_limit")
    if residual > 1:
        failed.append("energy")
    return dict(
        failures=failed,
        rail=[rnd(minimum), rnd(maximum)],
        aux=[rnd(auxlo), rnd(auxhi)],
        transient=[rnd(min(x[5] for x in body)), rnd(max(x[7] for x in body))],
        ma=[rnd(1000 * tail_i), rnd(1000 * brake_i)],
        peak=rnd(peak),
        headroom=rnd(min(minimum - 11.4, 12.6 - maximum)),
        ripple_mv=[rnd(v * 1000) for v in [rmin, ravg, rmax]],
        khz=[10 * min(x[3] for x in body), 10 * max(x[3] for x in body)],
        loss=rnd(worst_ldo),
        source=rnd(max(x[24] for x in body)),
        max_ambient_proxy=rnd(125 - 167.8 * worst_ldo),
        residual_uj=rnd(residual),
    )


def report(data):
    need(
        [(*row["case"], *row["parameters"][:2]) for row in data]
        == [(*case, step, 0) for case in c.suite() for step in (10, 5)],
        "suite",
    )
    values = [assess(row) for row in data]
    pairs = list(zip(values[::2], values[1::2], strict=True))
    stats = []
    for bottom in c.BOTTOM:
        for ca in c.INJECT:
            group = [
                s for s, case in zip(pairs, c.suite(), strict=True) if (bottom, ca) == case[:2]
            ]
            both = [r for pair in group for r in pair]

            def field(k, both=both):
                return [min(r[k][0] for r in both), max(r[k][1] for r in both)]

            stats.append(
                dict(
                    bottom=bottom,
                    ca=ca,
                    passed=[sum(not p[j]["failures"] for p in group) for j in (0, 1)],
                    paired=sum(not a["failures"] and not b["failures"] for a, b in group),
                    margin=min(r["headroom"] for r in both),
                    rail=field("rail"),
                    aux=field("aux"),
                    transition=field("transient"),
                    min_rise_mv=min(r["ripple_mv"][0] for r in both),
                    min_avg_mv=min(r["ripple_mv"][1] for r in both),
                    meets=[
                        sum(
                            min(p[0]["ripple_mv"][0], p[1]["ripple_mv"][0]) >= threshold
                            for p in group
                        )
                        for threshold in (12, 20)
                    ],
                    peak=max(r["peak"] for r in both),
                    max_loss=max(r["loss"] for r in both),
                    ambient=min(r["max_ambient_proxy"] for r in both),
                    input=max(r["source"] for r in both),
                )
            )
    valid = [x for x in stats if x["paired"] == 30]
    best = max(valid, key=lambda r: (r["margin"], r["meets"])) if valid else None
    return dict(
        cases=len(pairs),
        windows=sum(len(x["windows"]) for x in data),
        disagree=sum(x["failures"] != y["failures"] for x, y in pairs),
        worst_error_uj=max(r["residual_uj"] for r in values),
        max_step_delta_mv=rnd(
            1e3 * max(abs(x["rail"][i] - y["rail"][i]) for x, y in pairs for i in (0, 1))
        ),
        candidates=stats,
        selected=[best["bottom"], best["ca"]] if best else None,
    )


def replay_gate(receipts):
    need(len(receipts) == 5 and [q["mutation"] for q in receipts] == [False] * 4 + [True], "replay")
    need(
        [x["case"][:2] for x in receipts]
        == [[r, a] for r in c.BOTTOM for a in c.INJECT] + [[51000, 2200]],
        "cross cases",
    )
    need(all(len(x["micro"]) == 5 and max(x["micro"]) < 10 for x in receipts[:4]), "reconstruction")
    need(
        receipts[4]["micro"][1] > 100000
        and receipts[3]["trace"] == receipts[4]["trace"]
        and receipts[3]["net"] != receipts[4]["net"],
        "suppression",
    )
