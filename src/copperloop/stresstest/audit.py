"""Attribute missed requirements to observable tests, never inferred intentions."""

import gzip
import io
import json

import numpy as np

from ..transferlab.contract import need
from . import study as s


def records(buf):
    with gzip.GzipFile(fileobj=io.BytesIO(buf)) as z:
        for expected, raw in zip(s.population(), z, strict=True):
            obj = json.loads(raw)
            product, name, parts = obj["case"]
            need((product, name, tuple(parts)) == expected, "case")
            yield obj


def first(row, arm):
    return [17 if x is None else x for x in row["trials"][arm]["first"]]


def verify(row):
    bio = row["case"]
    n = len(s.LABELS[bio[0]])
    lookup = {tuple(x): vs for x, vs in row["samples"]}
    need(len(lookup) == len(row["samples"]) and all(len(v) == n for v in lookup.values()), "meter")
    expected = row["expected"]
    need(
        len(expected) == n and len(row["worst"]) == n and all(0 <= x < 512 for x in row["worst"]),
        "endpoints",
    )
    seen = {s.ORIGIN}
    for arm in s.client.ARMS:
        run = row["trials"][arm]
        points = list(map(tuple, run["points"]))
        need(len(points) == len(set(points)) == 16 and s.ORIGIN not in points, "probes")
        seen.update(points)
        need(s.first([lookup[x] for x in [s.ORIGIN, *points]]) == run["first"], "first")
    need(seen == lookup.keys() and row["draws"][0] == first(row, "sample"), "history")


def inspect(row):
    case = row["case"]
    read, grades = s.adapters(case)
    need(s.line(s.evaluate(case)) == s.line(row), "individual replay")
    keys = s.LABELS[case[0]]
    nominal = dict((tuple(p), m) for p, m in row["samples"])[s.ORIGIN]
    reasons = []
    for i, margin in enumerate(grades):
        if margin >= 0:
            continue
        x = s.CORNERS[row["worst"][i]]
        need(read(x)[i] == margin, "witness")
        reasons.append(
            dict(
                requirement=keys[i],
                nominal=nominal[i],
                worst=margin,
                signs=x,
                observed={arm: row["trials"][arm]["first"][i] for arm in s.client.ARMS},
            )
        )
    axes = s.meter.LEVER_AXES if case[0] == "lever" else s.meter.HUB_AXES
    return dict(
        case=case,
        axes=axes,
        requirements=keys,
        failures=reasons,
        nominal=nominal,
        expected=grades,
        trials=row["trials"],
        readings=row["samples"],
    )


def counts(truth, detected, labels):
    bad = truth.any(axis=1)
    declined = detected.any(axis=1)
    missed = truth & ~detected
    wrong = detected & ~truth
    return dict(
        defective=int(bad.sum()),
        released=int((~declined).sum()),
        escaped=int((bad & ~declined).sum()),
        false_reject=int((~bad & declined).sum()),
        violations=int(truth.sum()),
        missed=int(missed.sum()),
        false_alarm=int(wrong.sum()),
        by_requirement={
            k: dict(violations=int(i), missed=int(j), false_alarm=int(w))
            for k, i, j, w in zip(
                labels, truth.sum(axis=0), missed.sum(axis=0), wrong.sum(axis=0), strict=True
            )
        },
    )


def spread(nums):
    return dict(
        min=int(nums.min()),
        max=int(nums.max()),
        mean=round(float(nums.mean()), 4),
        median=float(np.median(nums)),
    )


def summarize(family, rows):
    trials, truth, names, draws = [], [], [], []
    labels = s.LABELS[family]
    for row in rows:
        if row["case"][0] != family:
            continue
        verify(row)
        truth.append(row["expected"])
        names.append(row["case"][1])
        trials.append([first(row, a) for a in s.client.ARMS])
        draws.append(row["draws"])
    target = np.asarray(truth) < 0
    hits = np.array(trials, dtype=np.uint8)
    random = np.array(draws, dtype=np.uint8)
    need(random.shape == (len(names), 64, len(labels)) and random.max() <= 17, "draws")
    output = {}
    for a, arm in enumerate(s.client.ARMS):
        results = {}
        for n in s.COSTS:
            flags = hits[:, a, :] <= n
            metric = counts(target, flags, labels)
            if n == 16:
                metric["escape_examples"] = [
                    names[j] for j in np.flatnonzero(target.any(axis=1) & ~flags.any(axis=1))[:8]
                ]
                metric["omission_examples"] = [
                    names[j] for j in np.flatnonzero((target & ~flags).any(axis=1))[:8]
                ]
            results[str(n)] = metric
        output[arm] = results
    sensitivity = {}
    for k in s.COSTS:
        observed = random <= k
        missed = target[:, None, :] & ~observed
        sensitivity[str(k)] = dict(
            escaped=spread((target.any(axis=1)[:, None] & ~observed.any(axis=2)).sum(axis=0)),
            missed=spread(missed.sum(axis=(0, 2))),
        )
    need(all(v["0"] == output["sample"]["0"] for v in output.values()), "nominal")
    return dict(designs=len(names), arms=output, sampling=sensitivity)


def summarize_all(buf):
    def relevant(key):
        return summarize(key, records(buf))

    return {key: relevant(key) for key in s.LABELS}
