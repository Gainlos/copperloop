"""Independent one-pole solution and error bounds in SI units, time in microseconds."""

from math import exp, log


def pole(spec, case):
    rfeed = spec["R30"]
    total = spec["R32"] + spec["R33"]
    parallel = 1 / (1 / spec["R31"] + 1 / total)
    g = spec["R33"] / total
    # Transform SYS5 and its bias resistor to a Thevenin source under leakage.
    v_open = case["mv"] * 0.001 - rfeed * case["leak_ua"] * 1e-6
    settled = v_open * parallel / (parallel + rfeed)
    equivalent = parallel * rfeed / (parallel + rfeed)
    vshort = settled / (1 + equivalent)
    cap_uf = spec["C20"] * 1e4 * case["percent"] + case["extra_nf"] * 0.001
    first = 5.25 if case["mode"] == "remove" else vshort
    if case["mode"] == "held":
        settled = vshort
        equivalent /= 1 + equivalent
    return dict(
        initial_v=first,
        steady_v=settled,
        tau_us=equivalent * cap_uf,
        gain=g,
        lower=1.242 / (1 + spec["R34"] / spec["R35"]),
        upper=1.242 / (1 + spec["R36"] / spec["R37"]),
    )


def values(state, t):
    v = state["steady_v"] + (state["initial_v"] - state["steady_v"]) * exp(-t / state["tau_us"])
    return [v, v * state["gain"], state["lower"], state["upper"]]


def deadline(state):
    start = state["initial_v"]
    end = state["steady_v"]
    if start <= 0.5:
        return 0.0
    if end >= 0.5:
        return None
    return state["tau_us"] * log((start - end) / (0.5 - end))
