"""Prospective sampling and physical verification. Population is a single source project."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

from ..functional.analysis import enumerate_options
from ..functional.grade import engines, write_json
from .brief import PROJECT, PROTOCOL, TASKS
from .grade import evaluate, reference
from .solver import margins, solve

ARMS = ("unchanged", "dc", "nominal", "robust", "alternate", "opposite")


def control(task, arm):
    if arm == "opposite":
        other = next(t for t in TASKS.values() if t != task)
        return solve(other, "robust")
    return solve(task, arm)


def selection(task):
    options = enumerate_options(task)
    _, nominal, robust = margins(task, options)
    selected = {}

    def add(i, reason):
        entry = selected.setdefault(
            i, dict(id=f"{task.key}-{i + 1:04}", task=task.key, choices=options[i], reasons=[])
        )
        entry["reasons"].append(reason)

    for i, value in enumerate(nominal):
        if value >= 0:
            add(i, "nominal_pass")
    negative = [i for i, value in enumerate(nominal) if value < 0]
    for i in sorted(negative, key=lambda i: (-nominal[i], i))[:32]:
        add(i, "near_nominal_boundary")

    def rank(i):
        canonical = json.dumps(options[i], sort_keys=True, separators=(",", ":"))
        return sha256((task.key + canonical).encode()).hexdigest()

    for i in sorted((i for i in negative if i not in selected), key=rank)[:16]:
        add(i, "other_negative")
    for arm in ARMS:
        add(options.index(control(task, arm)), arm)
    return (
        dict(
            catalogue=len(options),
            predicted_nominal=int(sum(nominal >= 0)),
            predicted_robust=int(sum(robust >= 0)),
            selected=len(selected),
        ),
        [selected[i] for i in sorted(selected)],
    )


def plan():
    population = {}
    cases = []
    for task in TASKS.values():
        population[task.key], rows = selection(task)
        cases.extend(rows)
    return dict(protocol=PROTOCOL, project_sha256=PROJECT, population=population, cases=cases)


def run(root, out, workers):
    if workers not in (1, 2):
        raise ValueError("Use one or two concurrent runs")
    if out.resolve().is_relative_to((root / "stickhub").resolve()):
        raise ValueError("Keep the source project read-only")
    versions = engines()
    original = reference(TASKS["N01"], root)
    spec = plan()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", dict(**spec, engines=versions, protected=original))
    print(spec["population"], flush=True)

    def trial(case):
        start = time.monotonic()
        task = TASKS[case["task"]]
        folder = out / "cases" / case["id"]
        folder.mkdir(parents=True)
        submission = folder / "changes.json"
        write_json(
            submission,
            {ref: label for ref, label in case["choices"].items() if label != task.initial[ref]},
        )
        report = evaluate(
            task, root, submission, folder / "evidence", versions=versions, baseline=original
        )
        return dict(
            id=case["id"], status=report["status"], elapsed_s=round(time.monotonic() - start, 6)
        )

    errors = 0
    with (
        ThreadPoolExecutor(max_workers=workers) as pool,
        (out / "progress.jsonl").open("x", encoding="utf8") as stream,
    ):
        for i, row in enumerate(pool.map(trial, spec["cases"]), 1):
            print(json.dumps(row), file=stream, flush=True)
            errors += int(row["status"] == "runtime_error")
            if (
                i % 10 == 0
                or i == len(spec["cases"])
                or row["status"] not in ("pass", "electrical_failure")
            ):
                print(i, "/", len(spec["cases"]), row["id"], row["status"], flush=True)
    return 2 if errors else 0
