"""Compare one declared output-bank change to the original stress assumptions."""

from itertools import product

from ..blind.workorder import digest
from ..dockdiag import electrical as e
from ..dockdiag import transient
from ..transferlab.contract import need


def deck(step, uf):
    """Preserve every source, probe and simulation setting from the preceding check."""
    need(type(uf) in (int, float) and 1 <= uf <= 200, "bank")
    lines = transient.deck(step).decode("ascii").splitlines()
    index = 0
    for i, line in enumerate(lines):
        if not line.startswith("Cbulk"):
            continue
        cells = line.split()
        pct = e.FRACTION[index % len(e.FRACTION)]
        need(float(cells[3][:-1]) == e.CAP_UF * pct / 100 and cells[3].endswith("u"), "cap")
        cells[3] = f"{uf * pct / 100}u"
        lines[i] = " ".join(cells)
        index += 1
    need(index == 12, "branches")
    return ("\n".join(lines) + "\n").encode("ascii")


def price(uf, measured):
    need(set(measured) == {str(k) for k in transient.STEPS_NS}, "steps")
    labels = {
        transient.tag(t, a, f, d)
        for t, (a, _), f, d in product(e.TEMP, e.SWINGS, e.FRACTION, e.DELAY)
    }
    need(
        all(
            set(signals) == labels
            and all(type(v) is int and 1000000 < v < 5000000 for v in signals.values())
            for signals in measured.values()
        ),
        "readings",
    )
    records = e.grid()
    rows = []
    for point in records:
        change = point["new_ma"] - point["old_ma"]
        f = point["effective_pct"]
        lost = change * point["delay_us"] / (f / 100)
        adjusted = point["end_mv"] + lost * (1 / e.CAP_UF - 1 / uf)
        end_uv = round(adjusted * 1000)
        key = transient.tag(point["temp_c"], point["old_ma"], f, point["delay_us"])
        readings = [m[key] + round((point["initial_mv"] - 3300) * 1000) for m in measured.values()]
        ok = e.SCALE[0] * 1000 <= end_uv <= e.SCALE[1] * 1000
        need(
            all((e.SCALE[0] * 1000 <= v <= e.SCALE[1] * 1000) == ok for v in readings),
            "classification",
        )
        error = max(abs(v - end_uv) for v in readings)
        need(max(readings) - min(readings) <= 100 and error <= 100, "step_convergence")
        rows.append(
            dict(
                prior=point["within"],
                within=ok,
                error_uv=error,
                direction="rise" if change > 0 else "fall",
                pct=f,
                delay=point["delay_us"],
            )
        )
    return rows


def report(order, record):
    uf = order["metrics"]["nominal_pf"] / 1000000
    need(uf == 1 + sum(p["pf"] for p in order["items"].values()) / 1000000, "values")
    need(record["decks"] == {str(n): digest(deck(n, uf)) for n in transient.STEPS_NS}, "decks")
    results = price(uf, record["measured"])
    # Each v73 limit is linear in the effective capacitance.
    rate = min(r["limit_us"] / (r["effective_pct"] / 100 * e.CAP_UF) for r in e.grid())
    edge = 10 / rate
    return dict(
        count=len(results),
        before=sum(r["prior"] for r in results),
        after=sum(r["within"] for r in results),
        lost=sum(r["prior"] and not r["within"] for r in results),
        gained=sum(not r["prior"] and r["within"] for r in results),
        max_error_uv=max(r["error_uv"] for r in results),
        failures=[
            dict(direction=k, pct=f, delay=d, n=count)
            for k, f, d in product(("rise", "fall"), e.FRACTION, e.DELAY)
            if (
                count := sum(
                    not r["within"] and (r["direction"], r["pct"], r["delay"]) == (k, f, d)
                    for r in results
                )
            )
        ],
        required_uf=round(edge, 5),
        constant_uf=45,
        c2_percent_if_rest_at_quarter=round(edge - 45 / 4, 5),
        c2_percent_if_rest_at_half_20us=round(2 * edge - 45 / 2, 5),
        threshold_us_at_quarter=round(uf * rate * 0.25, 6),
    )
