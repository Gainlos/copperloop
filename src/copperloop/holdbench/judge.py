"""Check deadline coverage and the entire post-entry suffix independently."""

from bisect import bisect_right

from ..transferlab.contract import need
from . import schedule as s

MS = 1_000_000_000
MA = 1_000_000


def grade(label, p, restore):
    clock = p["clocks"]
    values = p["amps"]
    need(len(values) + 1 == len(clock) > 1002 and all(type(t) is int for t in clock), "cycles")
    need(0 <= clock[0] <= 50_000_000 and 20_220_000_000 <= clock[-1] <= 20_249_900_000, "coverage")
    need(
        all(0 < (b - a) < 25_000_000 for a, b in zip(clock[:-1], clock[1:], strict=True)),
        "cycle clock",
    )
    need(
        all(
            all(type(x) is int for x in line)
            and 0 <= line[1] <= line[0] <= line[2]
            and len(line) == 3
            for line in values
        ),
        "amps",
    )
    left, right, extreme, end = p["times"]
    need(
        0 < left < 10 * MS <= right <= extreme <= end
        and right - left <= 50001
        and 20_249_849_999 <= end <= 20_249_900_000
        and p["post"] >= 204996,
        "10 ms",
    )
    need(len(p["contact"]) == 3 and p["contact"][2] >= p["contact"][1] >= 0, "contact")
    need(len(p["edge"]) == 4 and all(len(c) == 801 for c in p["edge"]), "snippet")
    pressed = restore or label == "hot"
    lo, hi = (180, 220) if restore else (50, 100) if label == "hot" else (45, 55)
    due = bisect_right(clock, 20 * MS) - 1
    need(0 < due < len(values) - 2 and clock[due] <= 20 * MS < clock[due + 1], "20 ms")
    bad = [i for i, x in enumerate(values) if not lo * MA <= x[0] <= hi * MA]
    first = bad[-1] + 1 if bad else 0
    observed = clock[first + 1] if first < len(values) else None
    failures = []
    if p["contact"][2] > 5 * MA:
        failures.append("contact")
    if observed is None or observed > 20 * MS:
        failures.append("deadline")
    logic_ok = p["brake"][0] >= 3_500_000 if pressed else p["brake"][1] <= 1_500_000
    if not logic_ok:
        failures.append("logic")
    if max(q[2] for q in values) > 360 * MA:
        failures.append("peak")

    def mean(j, k):
        weight = sum(values[i][0] * (clock[i + 1] - clock[i]) for i in range(j, k))
        return round(weight / (clock[k] - clock[j]) / MA, 6)

    early = bisect_right(clock, 200_000_000) - 1
    need(early >= 5, "short window")
    return dict(
        target=[lo, hi],
        onset_us=observed / 1e6 if observed else None,
        remaining_us=(20 * MS - observed) / 1e6 if observed else None,
        post=p["post"],
        peak_ma=p["contact"][2] / MA,
        bad=len(bad),
        index=due,
        crossing=values[due][0] / MA,
        short=mean(early - 5, early),
        late=mean(due, len(values)),
        ripple=(max(q[2] for q in values[due:]) - min(q[1] for q in values[due:])) / MA,
        failures=failures,
    )


def verdict(case):
    label, lamp = case["case"]
    need((label, lamp) in s.cases() and len(case["phases"]) == 2, "case")
    records = [grade(label, p, idx == 1) for idx, p in enumerate(case["phases"])]
    return dict(
        case=case["case"],
        samples=case["samples"],
        phases=records,
        failures=sorted(set(records[0]["failures"] + records[1]["failures"])),
    )


def summarize(data):
    need([tuple(case["case"]) for case in data] == s.cases(), "order")
    records = [verdict(case) for case in data]
    nominal = [r for r in records if r["case"][0] != "isolated"]
    controls = [r for r in records if r["case"][0] == "isolated"]
    phases = [p for r in nominal for p in r["phases"]]
    return dict(
        passed=sum(not r["failures"] for r in nominal),
        cases=len(nominal),
        negative=[r["failures"] for r in controls],
        samples=sum(c["samples"] for c in data),
        cycles=sum(len(p["amps"]) for c in data for p in c["phases"]),
        post=sum(p["post"] for c in data for p in c["phases"]),
        slowest=max((p["onset_us"] for p in phases if p["onset_us"] is not None), default=None),
        drift=round(max(abs(p["short"] - p["late"]) for p in phases), 6),
        contact=max(p["peak_ma"] for p in phases),
        isolated=max(r["phases"][0]["peak_ma"] for r in controls),
    )
