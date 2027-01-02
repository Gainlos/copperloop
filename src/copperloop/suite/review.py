"""Reconcile two native runs with fixed physical artifacts and independent grid labels."""

import math
from collections import Counter
from copy import deepcopy
from itertools import pairwise

from ..design import audit as design
from ..design.contract import GRID
from ..design.runner import BRIEFS
from ..functional.calibration import TARGET
from ..functional.grade import write_json
from . import mutations
from .audit import read
from .pack import digest, require


def repeat_on_grid(tracks):
    """Independent reference from the requested integer lattice, one edge at a time."""
    seen = set()
    extra = 0
    for line in tracks:
        for a, b in pairwise(line["points"]):
            x, y = a
            u, v = b
            count = max(abs(u - x), abs(v - y))
            dx, dy = (u - x) // count, (v - y) // count
            for i in range(count):
                start = x + dx * i, y + dy * i
                end = start[0] + dx, start[1] + dy
                k = line["layer"], *sorted((start, end))
                if k in seen:
                    extra += math.hypot(dx, dy)
                seen.add(k)
    return round(extra * GRID, 6)


def raw(folder, row, *, legacy):
    sub = folder / "design.json"
    require(sub.read_bytes() == mutations.payload(row["design"]), "Unexpected design bytes")
    return design.audit_native(
        folder / "evidence", sub.read_bytes(), row, brief=BRIEFS[row["task"]], _legacy=legacy
    )


def pair(row, before, after):
    require(before.get("native") and after.get("native"), "Missing physical measurement")
    identity = {k: row[k] for k in ("task", "arm", "expected", "submission")}
    k = row["task"]
    extra = repeat_on_grid(row["design"]["tracks"])
    old = before["native"]
    current = after["native"]
    require(current["saved_sha256"] == old["saved_sha256"], "Different saved artifacts")
    # The contract has not changed. Only the implementation of duplicate detection has.
    target = deepcopy(old)
    if extra:
        target["geometry"].update(repeated_mm=extra, copper=False)
    require(target == current, "Unexpected change in physical evidence")
    if old["geometry"]["copper"] and extra:
        require(not after["values"], "Simulator ran on unmeasurable design")
    else:
        require(before["values"] == after["values"], "Unrelated measurements changed")
    first, second = [design._score(row, case, brief=BRIEFS[k]) for case in (before, after)]
    require(not first["disagreements"] and not second["disagreements"], "Numerical disagreement")
    require(first["passed"] is not None and second["passed"] is not None, "Missing verdict")
    return dict(
        **identity,
        before=first["passed"],
        after=second["passed"],
        repeated_mm=extra,
        drc=current["drc"],
        opens=current["opens"],
        saved_sha256=current["saved_sha256"],
        before_probes=first["probes"],
        after_probes=second["probes"],
    )


def summary(data):
    rows = mutations.expand(data["seeds"])
    trials = []
    for r, v in zip(rows, data["evidence"], strict=True):
        require(v["submission"] == r["submission"], "Wrong ordering")
        restored = deepcopy(v["before"])
        restored["native"]["geometry"] = v["geometry"]
        restored["values"] = v["values"]
        restored["native"]["saved_sha256"] = v["updated_saved_sha256"]
        require(
            digest(restored["native"]) == v["updated_native_sha256"], "Changed saved observations"
        )
        trials.append(pair(r, v["before"], restored))

    def counts(key):
        return dict(
            correct=sum(t["expected"] == t[key] for t in trials),
            false_accepts=sum(not t["expected"] and t[key] for t in trials),
            false_rejects=sum(t["expected"] and not t[key] for t in trials),
            probes=sum(t[key + "_probes"] for t in trials),
        )

    result = counts("after")
    return dict(
        protocol=mutations.PROTOCOL,
        engines=TARGET,
        models=0,
        input_sha256=digest(mutations.plan(rows, TARGET)),
        designs=len(BRIEFS),
        comparisons=len(trials),
        legal=sum(t["expected"] for t in trials),
        flips_by_variant=dict(Counter(t["arm"] for t in trials if t["before"] != t["after"])),
        hash_matches=sum(bool(t["saved_sha256"]) for t in trials),
        before=counts("before"),
        after=result,
        accepted=result["correct"] == len(trials),
        archive_sha256=digest(data),
        trials=trials,
    )


def compare(prior, updated, out):
    require(
        not any(out.resolve().is_relative_to(p.resolve()) for p in (prior, updated)),
        "Separate output",
    )
    compact = (prior / "evidence.json").is_file()
    if compact:
        check(prior)
        stored = read(prior / "evidence.json")
        seeds = stored["seeds"]
    else:
        seeds = read(prior / "controls.json")
    rows = mutations.expand(seeds)
    plan = mutations.plan(rows, TARGET)
    require(
        read(updated / "controls.json") == seeds
        and read(updated / "plan.json") == plan
        and (compact or read(prior / "plan.json") == plan),
        "Plans differ",
    )
    evidence = []
    for i, row in enumerate(rows):
        if compact:
            first = stored["evidence"][i]["before"]
        else:
            first = raw(prior / row["task"] / row["arm"], row, legacy=True)
        second = raw(updated / row["task"] / row["arm"], row, legacy=False)
        pair(row, first, second)
        evidence.append(
            dict(
                submission=row["submission"],
                before=first,
                geometry=second["native"]["geometry"],
                updated_saved_sha256=second["native"]["saved_sha256"],
                updated_native_sha256=digest(second["native"]),
                values=second["values"],
            )
        )
    data = dict(seeds=seeds, evidence=evidence)
    result = summary(data)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "evidence.json", data)
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = read(archive / "evidence.json")
    result = summary(data)
    require(result == read(archive / "summary.json"), "Review results")
    return result
