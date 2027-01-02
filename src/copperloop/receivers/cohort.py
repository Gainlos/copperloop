"""Single-delivery public controls and isolated gate faults on four projects."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import product

from ..functional.grade import engines, write_json
from .grade import baseline, evaluate
from .solver import ARMS, feasible_pairs, solve
from .spec import BOARDS, PROTOCOL


def counterexample(bench, fault):
    """Keep every output compliant and deliberately fail exactly one joint constraint."""
    if fault not in ("current", "part_variety") or bench.dynamic:
        raise ValueError("Expected a shared DC constraint")
    options = [feasible_pairs(bench, i) for i in range(len(bench.branches))]
    limit = bench.circuit.scenarios[0].checks[-1].high
    for combo in product(*options):
        labels = [v for pair in combo for v in (pair.top, pair.down)]
        if (sum(p.peak for p in combo) > limit) == (fault == "current") and (
            len(set(labels)) > bench.max_labels
        ) == (fault == "part_variety"):
            return dict(zip(bench.circuit.initial, labels, strict=True))
    raise ValueError("No isolated counterexample in catalogue")


def study():
    cases = []
    for bench in BOARDS.values():
        for arm in ARMS:
            cases.append(dict(task=bench.key, arm=arm, choices=solve(bench, arm)))
        if not bench.dynamic:
            for fault in ("current", "part_variety"):
                cases.append(
                    dict(task=bench.key, arm=f"fault_{fault}", choices=counterexample(bench, fault))
                )
    return dict(
        protocol=PROTOCOL,
        budget=1,
        agent="not_run",
        projects={b.key: b.source["digest"] for b in BOARDS.values()},
        cases=cases,
    )


def run(root, out, workers):
    if any(out.resolve().is_relative_to((root / b.family).resolve()) for b in BOARDS.values()):
        raise ValueError("Choose output away from all pinned sources")
    spec = study()
    versions = engines()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", dict(**spec, engines=versions))

    def check(bench):
        try:
            control = baseline(bench, root)
        except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError):
            control = None  # Retry separately per case and preserve each runtime failure.
        progress = []
        for row in spec["cases"]:
            if row["task"] != bench.key:
                continue
            start = time.monotonic()
            case = out / bench.key / row["arm"]
            case.mkdir(parents=True)
            changes = {k: v for k, v in row["choices"].items() if v != bench.circuit.initial[k]}
            write_json(case / "changes.json", changes)
            report = evaluate(
                bench,
                root,
                case / "changes.json",
                case / "evidence",
                versions=versions,
                original=control,
            )
            record = dict(
                task=bench.key,
                arm=row["arm"],
                status=report["status"],
                elapsed_s=round(time.monotonic() - start, 6),
            )
            print(json.dumps(record), flush=True)
            progress.append(record)
            write_json(case / "time.json", record)
        return progress

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = [row for rows in pool.map(check, BOARDS.values()) for row in rows]
    write_json(out / "progress.json", results)
    return 2 if any(r["status"] == "runtime_error" for r in results) else 0
