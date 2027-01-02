"""Independently check numeric convergence and keep time-specific outcomes separate."""

import hashlib

from . import analytic, cases, spice


def flags(point, *, reverse=False):
    _, sense, low, high = point
    return ((sense < low) if reverse else (sense > low)) and sense < high


def classify(trace, mode, *, reverse=False):
    pairs = [flags(pt, reverse=reverse) for pt in trace]
    t0 = next((t for t, flag in zip(cases.TICKS, pairs, strict=True) if flag), None)
    stable = next(
        (
            cases.TICKS[i]
            for i in range(len(trace))
            if pairs[i] and (i == 0 or not pairs[i - 1]) and all(pairs[i:])
        ),
        None,
    )
    low = trace[99][0] <= 500000
    # This only reports the voltage at 5 ms, not a firmware or system verdict.
    return dict(
        out_5_uv=trace[99][0],
        shed_5=low,
        window_5=pairs[99],
        window_25=pairs[-1],
        first_window_us=t0,
        stable_from_us=stable,
        held_false_positive=mode == "held" and any(pairs),
        transient_only=t0 is not None and stable is None,
    )


def validate(spec, items, step, record):
    code = spice.deck(spec, items, step)[0]
    cases.demand(hashlib.sha256(code).hexdigest() == record["deck"], "deck")
    cases.demand(len(record["batch"]) == len(items), "batch")
    worst = 0.0
    for case, trace in zip(items, record["batch"], strict=True):
        model = analytic.pole(spec, case)
        cases.demand(len(trace) == len(cases.TICKS), "length")
        for time, row in zip(cases.TICKS, trace, strict=True):
            cases.demand(len(row) == 4 and all(type(n) is int for n in row), "samples")
            ref = analytic.values(model, time)
            worst = max(worst, *(abs(a * 1e6 - b) for a, b in zip(ref, row, strict=True)))
    cases.demand(worst <= 1000, "calibration")
    return round(worst, 4)


def grid(doc):
    values = doc["network"]["values"]
    scenarios = cases.cases()
    errors = {}
    streams = []
    data = doc["results"]["grid"]
    cases.demand(set(data) == {"10", "5"}, "resolutions")
    for step in cases.STEPS:
        groups = data[str(step)]
        cases.demand(len(groups) == 12, "incomplete")
        errors[str(step)] = max(
            validate(values, scenarios[i * 9 : (i + 1) * 9], step, q) for i, q in enumerate(groups)
        )
        streams.append([trace for batch in groups for trace in batch["batch"]])
    difference = max(
        abs(a - b)
        for one, two in zip(*streams, strict=True)
        for u, v in zip(one, two, strict=True)
        for a, b in zip(u, v, strict=True)
    )
    cases.demand(difference <= 1000, "step drift")
    classified = []
    for i, (case, slow, fast) in enumerate(zip(scenarios, *streams, strict=True)):
        a, b = (classify(trace, case["mode"]) for trace in (slow, fast))
        classified.append(
            dict(id=i, **case, **b, step_flip=any(a[k] != b[k] for k in b if k != "out_5_uv"))
        )
    return errors, difference, classified


def controls(doc):
    probes = doc["results"]["probes"]
    cases.demand(set(probes) == set(cases.probes()), "probe identity")
    answers = {}
    for name, record in probes.items():
        spec = {**doc["network"]["values"], **cases.probes()[name]}
        error = validate(spec, cases.controls(), 5, record)
        traces = record["batch"]
        answers[name] = dict(
            error_uv=error,
            discharge_uv=traces[0][99][0],
            recovered=flags(traces[1][-1]),
            fault_as_clear=flags(traces[2][-1]),
        )
    trip = probes["intact"]["batch"][2]
    inverted = classify(trip, "held", reverse=True)
    cases.demand(inverted["held_false_positive"], "incorrect polarity")
    cases.demand(
        answers["intact"]["recovered"] and not answers["intact"]["fault_as_clear"], "positive"
    )
    cases.demand(
        all(
            v["discharge_uv"] > 500000 or not v["recovered"]
            for k, v in answers.items()
            if k != "intact"
        ),
        "mutation",
    )
    return answers


def summary(doc):
    err, delta, rows = grid(doc)
    probes = controls(doc)
    by_mode = {}
    for mode in cases.AXES[0]:
        items = [i for i in rows if i["mode"] == mode]
        by_mode[mode] = dict(
            cases=len(items),
            over_5=sum(not i["shed_5"] for i in items),
            in_window_5=sum(i["window_5"] for i in items),
            in_window_25=sum(i["window_25"] for i in items),
            transient_only=sum(i["transient_only"] for i in items),
            faults_as_clear=sum(i["held_false_positive"] for i in items),
        )
    return dict(
        count=len(rows),
        peak_error_uv=err,
        peak_delta_uv=delta,
        decision_flips=sum(i["step_flip"] for i in rows),
        scenarios=by_mode,
        negative_controls=len(probes),
        simulation_only=True,
    )
