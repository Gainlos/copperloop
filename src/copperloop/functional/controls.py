"""One-submission controls using only the public component catalogue and requirements."""

from pathlib import Path

from .analysis import enumerate_options, margins
from .fixture import render
from .grade import engines, grade, write_json
from .spec import PROTOCOL, TASKS

ARMS = ("unchanged", "minimal", "robust", "alternate")


def propose(task, arm):
    if arm == "unchanged":
        return task.initial
    options = enumerate_options(task)
    nominal, worst = margins(task, options)
    if arm == "minimal":
        # Prefer fewer edits among nominally passing designs. Ignore tolerance extremes.
        def rank(i):
            changes = sum(options[i][ref] != label for ref, label in task.initial.items())
            return nominal[i] < 0, changes, -nominal[i], i

        return options[min(range(len(options)), key=rank)]
    if arm not in ("robust", "alternate"):
        raise ValueError("Unknown control")
    ranked = sorted(range(len(options)), key=lambda i: (-worst[i], i))
    return options[ranked[int(arm == "alternate")]]


def run(out: Path):
    versions = engines()
    out.mkdir(parents=True, exist_ok=False)
    trials = []
    for task in TASKS.values():
        for arm in ARMS:
            folder = out / task.key / arm
            folder.mkdir(parents=True)
            choices = propose(task, arm)
            path = folder / "submission.kicad_pcb"
            path.write_bytes(render(task, choices))
            report = grade(task, path, folder / "evidence", versions=versions)
            trials.append(
                dict(
                    task=task.key,
                    arm=arm,
                    choices=choices,
                    submitted_sha256=report.get("submitted_sha256"),
                    status=report["status"],
                    nominal_passed=report.get("nominal_passed"),
                    worst_margin=report.get("worst_margin"),
                )
            )
    passed = all(
        t["status"]
        in {
            "unchanged": {"electrical_failure"},
            "minimal": {"pass", "electrical_failure"},
            "robust": {"pass"},
            "alternate": {"pass"},
        }[t["arm"]]
        for t in trials
    )
    report = dict(
        protocol=PROTOCOL,
        engines=versions,
        submissions_per_trial=1,
        trials=trials,
        accepted=passed,
        agent="not_run",
    )
    write_json(out / "controls.json", report)
    return report
