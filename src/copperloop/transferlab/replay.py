"""Apply contact-level checks to fresh v46 measurements without rewriting either."""

from copy import deepcopy
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from . import audit, contacts, qualification, validation
from .contract import JOBS, need


def policy(folder):
    previous = folder.parent / "v46"
    return dict(
        schema="recorded-open-contacts-1",
        inputs=validation.pinned(previous),
        previous=validation.RESULTS,
        docs={k: digest((folder / k).read_bytes()) for k in ("PLAN.md", "contacts.json")},
        modules={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("validation", "contacts", "replay")
        },
    )


def lock(folder):
    spec = canonical(policy(folder))
    need((folder / "protocol.json").read_bytes() == spec, "replay_policy")
    return digest(spec)


def catalog(folder):
    cases = parse((folder / "contacts.json").read_bytes())
    need(cases.keys() == JOBS.keys(), "contact_roster")
    return {k + "/open": (v["saved"], contacts.alternatives(k, v)) for k, v in cases.items()}


def run(folder, cache, image, out):
    from ..revision import core

    policy = lock(folder)
    catalog(folder)
    core._fresh(out, (folder, cache))
    data = qualification.run(folder.parent / "v46", cache, image, out)
    need(lock(folder) == policy, "policy_drift")
    core._write_record(
        out / "review.json", dict(policy=policy, measurement=digest(canonical(data)))
    )
    return data


def normalize(record, expected):
    copy = deepcopy(record)
    evidence = {}
    for name, (board, choices) in expected.items():
        row = copy["cases"][name]
        if "physical" not in row:
            evidence[name] = None
            continue
        physical = row["physical"]
        after = physical["after"]
        value = after["diagnostics"]
        need(
            row["status"] == "physical_failure"
            and after["saved"] == board
            and after["violations"]["opens"]["error"] == 1
            and after["types"]["unconnected_items"] == 1
            and not physical["checks"]["native"]
            and not physical["checks"]["diagnostics"]
            and all(v for k, v in physical["checks"].items() if k not in ("native", "diagnostics"))
            and value in choices,
            "unrecognized_cut",
        )
        evidence[name] = dict(digest=value, ordered_endpoints=choices[value], possible=len(choices))
        after["diagnostics"] = min(choices)
    return copy, evidence


def compare(folder, a, b):
    policy = lock(folder)
    previous = folder.parent / "v46"
    validation.load(previous)
    base = parse((previous / "measurements.json").read_bytes())
    pairs = ("policy", "sources", "participants", "image", "submissions")
    for frame in (a, b):
        need(all(canonical(frame[k]) == canonical(base[k]) for k in pairs), "changed_experiment")
    scores = [validation.scores(previous, d) for d in (a, b)]
    strict = audit.combine(a, b, *scores)
    expected = catalog(folder)
    x, left = normalize(a, expected)
    y, right = normalize(b, expected)
    report = audit.combine(x, y, *scores)
    counts = report["totals"]
    counts.update(
        equivalent=counts["identical"],
        identical=strict["totals"]["identical"],
        strict_controls=strict["totals"]["validated_controls"],
        changed_witnesses=sum(left[k] != right[k] for k in left),
    )
    return dict(report, protocol=policy, strict=strict["totals"], observations=[left, right])
