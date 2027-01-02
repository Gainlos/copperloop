"""Reconstruct per-project paired outcomes and partial-identification bounds."""

import re
from collections import Counter
from statistics import fmean, median
from uuid import UUID

from ..functional.grade import write_json
from ..receivers.spec import BOARDS
from ..suite import policies, registry
from ..suite.pack import digest, require
from . import intake, plan

MEASURES = ("pass@1", "pass@k", "pass^k")
GRADED = ("pass", "parts_failure", "electrical_failure", "physical_failure", "invalid_artifact")


def rates(wins, k):
    return dict(zip(MEASURES, (wins / k, int(wins > 0), int(wins == k)), strict=True))


def means(rows):
    return {key: fmean(row[key] for row in rows) if rows else None for key in MEASURES}


def subtract(a, b):
    return {k: a[k] - b[k] if a[k] is not None else None for k in MEASURES}


def telemetry(rows, key):
    values = [r[key] for r in rows if r.get(key) is not None]
    require(all(type(v) is int and v >= 0 for v in values), "Bad trial timing")
    return dict(
        observed=len(values),
        median=median(values) if values else None,
        total=sum(values) if values else None,
    )


def usage(records):
    result = {}
    for key in intake.USAGE:
        values = [r["usage"][key] for r in records if r.get("usage", {}).get(key) is not None]
        allowed = (float, int) if key == "cost_usd" else (int,)
        require(all(type(v) in allowed and v >= 0 for v in values), "Bad usage")
        result[key] = dict(observed=len(values), total=sum(values) if values else None)
    return result


def verify(row, task):
    status = row["status"]
    expected = {"actor", "repeat", "task", "status"}
    if status == "missing":
        require(row.keys() == expected, "Unexpected data on missing attempt")
        return
    expected.update(("trial_id", "task_checksum", "total_ms", "participant_ms", "usage"))
    require(
        str(UUID(row["trial_id"])) == row["trial_id"]
        and re.fullmatch("[a-f0-9]{64}", row["task_checksum"]),
        "Bad trial identity",
    )
    require(
        row["usage"].keys() == set(intake.USAGE)
        and type(row["total_ms"]) is int
        and (row["participant_ms"] is None or 0 <= row["participant_ms"] <= row["total_ms"]),
        "Telemetry mismatch",
    )
    require(status in GRADED or status in intake.ISSUES, "Unknown verdict")
    if status in intake.ISSUES:
        expected.add("error")
        require(
            re.fullmatch("[A-Za-z][A-Za-z0-9_.]{0,119}", row["error"])
            and (status == "budget_exhausted") == (row["error"] in intake.DEADLINES),
            "Invalid error classification",
        )
    elif status == "invalid_artifact":
        expected.add("reason")
        require(
            row["reason"]
            in (
                "missing_or_linked_changes",
                "changes_too_large",
                "duplicate_reference",
                "invalid_changes_json",
                "outside_work_order",
                "outside_catalogue",
            ),
            "Invalid rejection",
        )
    else:
        expected.update(("choices", "submission_sha256"))
        task.circuit.validate(row["choices"])
        if status != "physical_failure":
            expected.update(("values", "grade_sha256", "saved_sha256"))
    require(row.keys() == expected, "Unexpected trial data")
    require(
        all(re.fullmatch("[a-f0-9]{64}", row[k]) for k in expected if k.endswith("_sha256")),
        "Invalid fingerprint",
    )
    if "values" not in row:
        return
    outcome, _ = policies.observation(task, row["choices"], row["values"])
    require(outcome["status"] == status, "Recorded outcome disagrees with probes")
    return outcome


def cell(rows):
    k = len(rows)
    wins = sum(r["status"] == "pass" for r in rows)
    missing = sum(r["status"] in intake.ISSUES for r in rows)
    observations = [r["observed"] for r in rows if r["observed"]]
    return dict(
        passes=wins,
        graded=k - missing,
        failed_tasks=k - wins - missing,
        rates=rates(wins, k) if not missing else None,
        lower=rates(wins, k),
        upper=rates(wins + missing, k),
        distinct_artifacts=len({r["submission_sha256"] for r in rows if "submission_sha256" in r}),
        distinct_grades=len({r["grade_sha256"] for r in rows if "grade_sha256" in r}),
        worst_margin=min((m["worst_margin"] for m in observations), default=None),
        mean_edits=fmean(m["edit_count"] for m in observations) if observations else None,
        failed_gates=dict(
            Counter(key for m in observations for key, value in m["gates"].items() if not value)
        ),
        probes=sum(m["probes"] for m in observations),
        disagreements=sum(len(m["disagreements"]) for m in observations),
    )


def metrics(records, cells, complete):
    rows = [cells[k] for k in complete]
    counter = Counter(r["status"] for r in records)
    return dict(
        planned=len(records),
        graded=sum(counter[k] for k in GRADED),
        passed=counter["pass"],
        failed_tasks=sum(counter[k] for k in GRADED[1:]),
        runtime_errors=counter["runtime_error"],
        budget_exhausted=counter["budget_exhausted"],
        missing=counter["missing"],
        status=dict(counter),
        paired=means([r["rates"] for r in rows]),
        lower=means([r["lower"] for r in cells.values()]),
        upper=means([r["upper"] for r in cells.values()]),
        total_ms=telemetry(records, "total_ms"),
        participant_ms=telemetry(records, "participant_ms"),
        usage=usage(records),
        probes=sum(c["probes"] for c in cells.values()),
        disagreements=sum(c["disagreements"] for c in cells.values()),
        distinct_artifacts=sum(c["distinct_artifacts"] for c in cells.values()),
    )


def summarize(schedule, records):
    plan.locked(schedule)
    actors = list(schedule["actors"])
    tasks = registry.selected("receivers")
    require(len({r["source_sha256"] for r in tasks.values()}) == len(tasks), "Repeated projects")
    ordered = [(b["actor"], b["repeat"], name) for b in schedule["batches"] for name in tasks]
    require(
        [(r["actor"], r["repeat"], r["task"]) for r in records] == ordered,
        "Missing, reordered or unplanned slots",
    )
    ids = set()
    checksums = {}
    groups = {(actor, name): [] for actor in actors for name in tasks}
    for r in records:
        name = r["task"]
        outcome = verify(r, BOARDS[tasks[name]["case"]])
        if r["status"] != "missing":
            require(r["trial_id"] not in ids, "Reused trial identifier")
            ids.add(r["trial_id"])
            require(
                checksums.setdefault(name, r["task_checksum"]) == r["task_checksum"],
                "Unpaired task checksum",
            )
        groups[r["actor"], name].append(dict(**r, observed=outcome))
    require(len(set(checksums.values())) == len(checksums), "Task checksum collision")
    cells = {a: {name: cell(groups[a, name]) for name in tasks} for a in actors}
    complete = [name for name in tasks if all(cells[a][name]["rates"] is not None for a in actors)]
    baseline = actors[0]
    stats = {
        a: metrics([r for r in records if r["actor"] == a], cells[a], complete) for a in actors
    }
    deltas = {
        a: dict(
            macro=subtract(stats[a]["paired"], stats[baseline]["paired"]),
            projects={
                name: subtract(cells[a][name]["rates"], cells[baseline][name]["rates"])
                for name in complete
            },
        )
        for a in actors[1:]
    }
    return dict(
        protocol=plan.PROTOCOL,
        scope=schedule["scope"],
        evidence="recorded_native",
        plan_sha256=digest(schedule),
        records_sha256=digest(records),
        actors=schedule["actors"],
        model_arms=sum(a["kind"] == "model" for a in schedule["actors"].values()),
        k=schedule["repeats"],
        planned=len(records),
        observed=len(ids),
        projects={k: r["family"] for k, r in tasks.items()},
        paired_projects=complete,
        excluded=[k for k in tasks if k not in complete],
        baseline=baseline,
        arms=stats,
        delta=deltas,
        by_task=cells,
        disagreements=sum(s["disagreements"] for s in stats.values()),
    )


def compile_jobs(schedule_path, bundle, jobs, out):
    require(
        all(not out.resolve().is_relative_to(p.resolve()) for p in (bundle, jobs)),
        "New archive required",
    )
    schedule = plan.locked(plan.read(schedule_path))
    require(
        plan.verify_inputs(bundle, schedule["verifier_image"]) == schedule["task_digests"],
        "Bundle mismatch",
    )
    records = intake.jobs(schedule, jobs)
    summary = summarize(schedule, records)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", schedule)
    write_json(out / "records.json", records)
    write_json(out / "summary.json", summary)
    return summary


def check(archive):
    schedule = plan.read(archive / "plan.json")
    records = plan.read(archive / "records.json")
    result = summarize(schedule, records)
    require(digest(result) == digest(plan.read(archive / "summary.json")), "Summary mismatch")
    return result
