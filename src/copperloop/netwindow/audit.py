"""Compare all reachable static designs and validate an independent solver trace."""

from collections import Counter
from itertools import product

import numpy as np

from ..blind.workorder import digest
from ..docking.contract import pin
from ..leverlab import check
from ..leverlab import fixture as f
from ..transferlab.contract import need
from . import analytic, bench, nodes


def census():
    networks = []
    for j, top in enumerate(nodes.TOPOLOGIES):
        options = []
        for design in product(*f.DOMAINS):
            margins, points = nodes.summarize(design, top)
            check.close(margins, analytic.evaluate(design, *top))
            if not j:
                check.close(margins, check.compute(design)[0])
            options.append([list(design), margins, points])
        networks.append(dict(top=list(top), choices=options, chosen=choose(options)))
    return dict(networks=networks)


def choose(options):
    eligible = (x for x in options if min(x[1][7:]) >= 0)
    return min(eligible, key=lambda k: (-min(k[1][:7]), k[0]))[0]


def inspect_table(table):
    entries = table["networks"]
    need(len(entries) == len(nodes.TOPOLOGIES), "networks")
    jobs = []
    results = []
    for top, entry in zip(nodes.TOPOLOGIES, entries, strict=True):
        choices = entry["choices"]
        need(tuple(entry["top"]) == top and len(choices) == 512, "topology")
        issues = Counter()
        good = 0
        for (design, values, witness), expected in zip(choices, product(*f.DOMAINS), strict=True):
            need(tuple(design) == expected and len(values) == len(witness) == 10, "design")
            for label, v, x, (a, b) in zip(f.LABELS, values, witness, nodes.RANGES, strict=True):
                need(type(x) is int and 0 <= x < nodes.COUNT and a <= x % 8 < b, "point")
                if v < 0:
                    issues[label] += 1
            good += int(min(values) >= 0)
        chosen = choose(choices)
        need(chosen == entry["chosen"], "representative")
        selected = next(x for x in choices if x[0] == chosen)
        margins, points = nodes.summarize(chosen, top)
        need(selected[1:] == [margins, points] and (min(margins) >= 0) == bool(good), "witness")
        jobs.append([list(top), chosen])
        results.append(
            dict(
                topology=list(top),
                selected=chosen,
                qualified=good,
                violations=dict(issues),
                bottleneck_mv=min(margins[:7]),
                failed=check.model.failed(margins),
            )
        )
    jobs.append([list(nodes.TOPOLOGIES[0]), list(f.PROBES[1])])
    return jobs, results


def validate_samples(jobs, records):
    need(len(jobs) == len(records) and len(jobs) > 0, "trials")
    controls = []
    for (top, design), rec in zip(jobs, records, strict=True):
        groups = rec["groups"]
        need(top == rec["topology"] and design == rec["design"] and len(groups) == 16, "trial")
        points = list(f.corners(design))
        for i, g in enumerate(groups):
            need(digest(bench.deck(points[64 * i : 64 * i + 64], top)[0]) == g["deck"], "netlist")
        data = np.asarray([g["nano"] for g in groups])
        need(data.shape == (16, 4, 320) and data.dtype.kind == "i", "readings")
        raw = data.transpose(1, 0, 2).reshape(4, 1024, 5)
        diff = np.max(np.abs(nodes.raw(design, top) * 1e9 - raw), axis=(0, 1))
        need(diff.max() < 1, "measurement")
        marks, where = nodes.summarize(design, top)
        for label, margin, point in zip(f.LABELS, marks, where, strict=True):
            observed = nodes.inspect(design, top, point)["margins"][label]
            need(abs(observed - margin) < 1.01e-6, "minimum")
        controls.append(
            dict(
                nv=round(float(max(diff[:4])), 6),
                na=round(float(diff[4]), 6),
                margins=marks,
                points=where,
                failures=check.model.failed(marks),
            )
        )
    return controls


def report(table, records):
    jobs, rows = inspect_table(table)
    observations = validate_samples(jobs, records)
    need(observations[-1]["failures"] == ["contact"], "negative control")
    return dict(
        jobs=jobs,
        observations=observations,
        networks=rows,
        total=len(rows) * 512,
        valid=sum(x["qualified"] for x in rows),
        readings=len(jobs) * nodes.COUNT * 5,
        domain=pin(f.LABELS),
    )
