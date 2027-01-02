"""Rebuild experimental cells without turning shadow diagnoses into new attempts."""

from collections import Counter
from itertools import product
from statistics import median

from ..adjudication import study
from ..blind.workorder import canonical
from ..transferlab.contract import need

CAPS = (20_000, 40_000, 80_000)
PRODUCTS = ("H01", "H02")
ROUNDS = (1, 2, 3)
BASELINES = ("fixed", "search")


def readout(row, pair):
    native = row["native"]
    delivered = row["participant"] == "delivered"
    need(delivered == (pair is not None) == (native is not None), "delivery_join")
    if delivered:
        identity = study.identity(row)
        need(canonical(identity) == canonical({k: pair[k] for k in identity}), "shadow_binding")
        need(row["status"] == native["status"], "score_binding")
    status = row["status"]
    if status == "budget_exhausted":
        cause = row["reason"]
        need(cause in {"output_cap", "timeout"}, "budget_reason")
    elif status == "invalid_submission":
        cause = row["reason"]
        need(cause == "invalid_schema", "invalid_reason")
    else:
        cause = "engine_error" if status == "runtime_error" and delivered else status
        need(
            cause in {"pass", "physical_failure", "electrical_failure", "engine_error"}
            and delivered,
            "unknown_status",
        )
    submitted = row.get("submitted", {}).get("design.json")
    seen = [
        e["design_sha256"]
        for e in row["events"]
        if e["action"] == "preview_design" and "feedback_sha256" in e
    ]
    need(len(seen) == row["previews"], "preview_evidence")
    costs = [e["tokens"] for e in row["events"] if e["tokens"] is not None]
    missing = len(row["events"]) - len(costs)
    if costs and not missing:
        need(
            [sum(z) for z in zip(*costs, strict=True)]
            == [row["input_tokens"], row["output_tokens"]],
            "usage_drift",
        )
    preview = None
    if delivered:
        need(submitted is not None, "missing_design")
        preview = "same" if submitted in seen else "different" if seen else "absent"
    return dict(
        id=row["id"],
        model=row["arm"],
        product=row["product"],
        repeat=row["repeat"],
        events=[
            dict(
                action=e["action"],
                tokens=e["tokens"],
                stop=e["stop"],
                remaining=e["limit"],
                recorded="feedback_sha256" in e
                or ("design_sha256" in e and e["action"] == "submit_design"),
                matches_final=submitted is not None and e.get("design_sha256") == submitted,
            )
            for e in row["events"]
        ],
        primary=status,
        reason=cause,
        shadow=pair and pair["shadow"],
        delivered=delivered,
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        tokens_observed=sum(sum(c) for c in costs) if row["events"] else None,
        missing_requests=missing,
        requests=len(row["events"]),
        seconds=row["elapsed_s"],
        previews=len(seen),
        preview=preview,
        gate_failures=sorted(k for k, v in native["gates"].items() if v is False) if native else [],
        submission=pair and pair["delivery"],
        evidence=pair and pair["native"],
        review_reason=pair and pair["reason"],
    )


def summarize(rows):
    count = len(rows)
    need(count > 0, "empty_group")
    passed = sum(r["primary"] == "pass" for r in rows)
    successes = sum(r["shadow"] == "pass" for r in rows)
    reasons = Counter(r["reason"] for r in rows)
    measured = [r for r in rows if r["delivered"]]
    previews = Counter(r["preview"] for r in measured)
    requests = sum(r["requests"] for r in rows)
    missing = sum(r["missing_requests"] for r in rows)
    tokens = (
        sum(r["tokens_observed"] for r in rows if r["tokens_observed"] is not None)
        if requests
        else None
    )
    return dict(
        attempts=count,
        delivered=len(measured),
        passed=passed,
        failed_tasks=count - passed,
        pass_at_1=passed / count,
        unresolved=reasons["engine_error"],
        ceiling=(passed + reasons["engine_error"]) / count,
        runtime_errors=reasons["engine_error"],
        budget_exhausted=reasons["timeout"] + reasons["output_cap"],
        reasons=dict(reasons),
        shadow_passed=successes,
        preview=dict(previews),
        same_preview_physical_failures=sum(
            r["preview"] == "same" and r["reason"] == "physical_failure" for r in measured
        ),
        reported_tokens=tokens,
        reported_tokens_per_pass=round(tokens / passed, 2)
        if passed and not missing and requests
        else None,
        missing_requests=missing,
        requests=requests,
        median_seconds=median(r["seconds"] for r in rows),
    )


def group(rows):
    need(
        len(rows) == 3
        and tuple(v["repeat"] for v in rows) == ROUNDS
        and len({(v["product"], v["model"]) for v in rows}) == 1,
        "three_sessions",
    )
    totals = summarize(rows)
    return dict(
        **totals,
        model=rows[0]["model"],
        product=rows[0]["product"],
        pass_at_3=int(totals["passed"] > 0),
        pass_all_3=int(totals["passed"] == 3),
        shadow_at_3=int(totals["shadow_passed"] > 0),
        shadow_all_3=int(totals["shadow_passed"] == 3),
        trials=rows,
    )


def stratum(rows, arms, cap, seconds):
    lookup = {(r["model"], r["product"], r["repeat"]): r for r in rows}
    need(
        len(lookup) == len(rows) and set(lookup) == set(product(arms, PRODUCTS, ROUNDS)),
        "incomplete_matrix",
    )
    cells = [group([lookup[a, p, j] for j in ROUNDS]) for a, p in product(arms, PRODUCTS)]
    totals = summarize(rows)
    totals.update(
        groups=len(cells),
        any_groups=sum(c["pass_at_3"] for c in cells),
        all_groups=sum(c["pass_all_3"] for c in cells),
        shadow_any_groups=sum(c["shadow_at_3"] for c in cells),
        shadow_all_groups=sum(c["shadow_all_3"] for c in cells),
    )
    return dict(cap=cap, seconds=seconds, totals=totals, cells=cells)


def paired(before, after):
    def indexed(data):
        return {
            (t["model"], t["product"], t["repeat"]): t for c in data["cells"] for t in c["trials"]
        }

    a, b = indexed(before), indexed(after)
    need(
        before["seconds"] == after["seconds"]
        and before["cap"] < after["cap"]
        and a.keys() == b.keys(),
        "not_paired",
    )

    def delta(keys):
        counts = Counter()
        for k in keys:
            first = a[k]["primary"] == "pass"
            last = b[k]["primary"] == "pass"
            label = ("both" if first else "gained") if last else ("lost" if first else "neither")
            counts[label] += 1
            if label == "gained" and b[k]["output_tokens"] > before["cap"]:
                counts["gained_above_old_limit"] += 1
        return dict(
            pairs=len(keys),
            **{
                n: counts[n]
                for n in ("both", "neither", "gained", "lost", "gained_above_old_limit")
            },
        )

    return dict(
        left=before["cap"],
        right=after["cap"],
        overall=delta(list(a)),
        products={p: delta([k for k in a if k[1] == p]) for p in PRODUCTS},
    )


def reduce(first, second, audit):
    original = first["trials"] + second["trials"]
    all_ids = {r["id"] for r in original}
    matches = {r["id"]: r for r in audit["pairs"]}
    need(
        len(all_ids) == len(original)
        and len(matches) == len(audit["pairs"])
        and matches.keys() == {r["id"] for r in original if r["participant"] == "delivered"},
        "cohort_coverage",
    )
    need(first["models"] == second["models"], "changed_models")
    models = {m["model"]: m for m in first["models"]}
    need(len(models) == len(first["models"]) == 4, "models")
    buckets = {key: [] for key in ("initial", "controls", *(str(n) for n in CAPS))}

    def add(r, k):
        need(
            (r["arm"] in BASELINES and r["config"] is None)
            if k == "controls"
            else r["config"] == models[r["arm"]],
            "arm_assignment",
        )
        buckets[k].append(readout(r, matches.get(r["id"])))

    for r in first["trials"]:
        add(r, "initial" if r["config"] else "controls")
    for r in second["trials"]:
        need(type(r["cap"]) is int and r["cap"] in CAPS, "output_budget")
        add(r, str(r["cap"]))
    entries = {"initial": stratum(buckets["initial"], models, 20_000, 240)}
    for cap in CAPS:
        entries[str(cap)] = stratum(buckets[str(cap)], models, cap, 1200)
    pairs = [
        paired(entries[str(x)], entries[str(y)])
        for x, y in ((20000, 40000), (40000, 80000), (20000, 80000))
    ]
    controls = stratum(buckets["controls"], BASELINES, None, None)
    return dict(
        models=list(models.values()),
        strata=entries,
        controls=controls,
        pairs=pairs,
        primary_attempts=sum(s["totals"]["attempts"] for s in entries.values()),
        historical_deliveries=sum(s["totals"]["delivered"] for s in entries.values()),
        carrier_count=1,
        products=len(PRODUCTS),
    )
