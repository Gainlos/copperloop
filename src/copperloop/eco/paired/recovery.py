"""Matched offline comparison of first actions when every probed pair conflicts."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

from ...benchmark.runner import workspace
from ...trial import kicad_version
from ..report import render
from ..runner import write
from . import fallback, study, transfer
from .orders import PAIRS
from .report import audit_view, passed, require
from .runner import export, replay_case

PROTOCOL = "eco-recovery-0.7.8"
ARMS = ("solver", "blind", "rescue")


def slots():
    for i, goal in enumerate(study.GOALS, 1):
        for arm in ARMS:
            yield arm, i, goal


def design(keys):
    return dict(
        cases=keys,
        limits=study.design(0)["limits"],
        schedule=[list(s) for s in slots()],
        policy_files=transfer.fingerprint(),
        fallback=sha256(Path(fallback.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
    )


def run(root, args):
    keys = list(dict.fromkeys(args.cases or PAIRS))
    data = dict(
        protocol=PROTOCOL,
        kicad=kicad_version(),
        model=None,
        design=design(keys),
        cases={k: dict(view=export(root / k, PAIRS[k], args.cache)[1], rows=[]) for k in keys},
    )
    write(root / "design.json", data)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [
            (
                k,
                pool.submit(
                    study.session,
                    root / k,
                    arm,
                    i,
                    goal,
                    None,
                    False,
                    controller=None if arm == "solver" else fallback.control,
                ),
            )
            for arm, i, goal in slots()
            for k in keys
        ]
        for k, job in jobs:
            data["cases"][k]["rows"].append(job.result())
    write(root / "summary.json", data)
    return data


def summarize(rows):
    return {arm: study.metrics([r for r in rows if r["arm"] == arm]) for arm in ARMS}


def compare(case, key):
    view = case["view"]
    audit_view(view, PAIRS[key])
    batches = {}
    comparisons = {}
    groups = {}
    for row, slot in zip(case["rows"], slots(), strict=True):
        arm, _, goal = slot
        (batch,) = row["probes"]
        result = dict(search=batch["search"], **batch["reply"])
        decision = fallback.choose(view, result, arm)
        study.validate_session(row, view, slot, batches, decision["proposal"], scripted=True)
        require(
            len(batch["sites"]) == 6 and all(e[1] == "success" for e in row["events"]),
            "deterministic batch",
        )
        group = groups.setdefault(goal, {})
        group[arm] = row
        ref = group["solver"]
        require(row["probes"] == ref["probes"], "unmatched probes")
        blocked = all(batch["reply"]["placement_problems"])
        if not blocked:
            require(
                row["attempts"] == ref["attempts"] and row["replies"] == ref["replies"],
                "changed clear path",
            )
        comparisons.setdefault(goal, dict(blocked=blocked, outcomes={}))["outcomes"][arm] = dict(
            **decision,
            passed=passed(row),
            attempts=len(row["attempts"]),
            placement_failures=sum(reply["stage"] == "placement" for reply in row["replies"]),
        )
    return dict(arms=summarize(case["rows"]), groups=comparisons)


def audit(data):
    try:
        plan = data["design"]
        keys = plan["cases"]
        require(
            data["protocol"] == PROTOCOL
            and data["model"] is None
            and keys
            and len(keys) == len(set(keys))
            and set(keys) == set(data["cases"]) <= set(PAIRS)
            and plan == design(keys),
            "recovery design",
        )
        boards = {k: compare(data["cases"][k], k) for k in keys}
        rows = [r for k in keys for r in data["cases"][k]["rows"]]
        blocked = [r for r in rows if all(r["probes"][0]["reply"]["placement_problems"])]
        return dict(boards=boards, totals=summarize(rows), blocked=summarize(blocked))
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed recovery archive") from exc


def report(root, data, stats):
    plots = {}
    for k, c in data["cases"].items():
        folder = root / k
        folder.mkdir(exist_ok=True)
        info = stats["boards"][k]
        render(
            folder,
            dict(
                **c,
                stats=info["arms"],
                groups=info["groups"],
                design=data["design"],
                model=None,
                kicad=data["kicad"],
            ),
            info,
            "search.html",
        )
        trial = next(
            (r["attempts"][-1] for r in c["rows"] if r["arm"] == "rescue" and passed(r)), None
        )
        plots[k] = dict(view=c["view"], trial=trial)
    render(root, dict(stats=stats, kicad=data["kicad"], plots=plots), stats, "recovery.html")


def main(args, prior):
    root = workspace(args.out)
    data = prior or run(root, args)
    stats = audit(data)
    if args.action == "replay":
        with ProcessPoolExecutor(max_workers=2) as pool:
            jobs = [
                pool.submit(
                    replay_case,
                    root / k,
                    k,
                    c["view"],
                    dict(sweep=[], copy=None),
                    c["rows"],
                    args.cache,
                )
                for k, c in data["cases"].items()
            ]
            for job in jobs:
                job.result()
        write(root / "summary.json", data)
    report(root, data, stats)
    # An expected abstention is a benchmark loss. Unexpected failures fail the audit.
    return 0
