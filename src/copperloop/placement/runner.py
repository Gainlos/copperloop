"""Local placement benchmark, calibrated controls and model-free replay."""

import asyncio
import json
from statistics import mean

from ..benchmark.runner import workspace
from ..models import DEFAULT_MODEL
from ..policies import add_policy_commands, checkpoint, select_policies
from ..real.sources import SOURCES
from ..trial import kicad_version
from .board import current, move, prepare_board
from .controller import COOPERATIVE, LIVE, MODES, execute, submit_goal
from .dataset import JOINT, LIMIT, TASKS, TRADE, Plan, Pose, goal_model
from .fixtures import BRIEFS
from .grade import grade, measure
from .search import observation

DATASET = "placement-0.5.6"


def arguments(cmd):
    from .study import arguments as study_arguments
    from .transfer import arguments as transfer_arguments

    actions = add_policy_commands(
        cmd, "place", "Evaluate local component placement and probe routing", TASKS, MODES
    )
    from .calibration import arguments as calibration_arguments

    calibration_arguments(actions)
    transfer_arguments(actions)
    study_arguments(actions)


def plain(value):
    return json.loads(json.dumps(value))


class Problem:
    def __init__(self, folder, task, source, opens):
        self.task = task
        self.project = folder / "before.kicad_pro" if task.board != "stm32" else None
        self.opens = opens
        reference = current(source, task)
        self.base = move(source, task, task.initial())
        self.view = observation(self.base, task)
        ref = measure(self.base, task, reference, folder / "reference", opens, self.project)
        self.reference = grade(ref, ref)
        self.start = self.submit(folder / "input", task.initial())
        if not ref["passed"] or not self.start["legal"] or self.start["passed"]:
            raise ValueError(f"Unexpected placement controls for {task.id}")

    def submit(self, folder, plan):
        measured = measure(self.base, self.task, plan, folder, self.opens, self.project)
        return grade(measured, self.reference)

    def evidence(self):
        return plain(
            dict(
                title=self.task.title,
                prompt=self.task.prompt,
                observation=self.view,
                reference=self.reference,
                initial=self.start,
            )
        )

    def extra_control(self, folder):
        """Same legal orientation, within both span limits, but route skew is too high."""
        plan = Plan(placements=[Pose(ref="U3", x=77.5, y=52.25, angle=180)])
        row = self.submit(folder, plan)
        if [k for k, v in row["checks"].items() if not v] != ["route_budget"]:
            raise ValueError("Expected route budget alone to reject near-connector placement")
        return row


def result(key, mode, attempts, error=None, usage=None):
    extra = {}
    if attempts and (key in BRIEFS or "trade" in attempts[0]):
        # Keep the best measured feasible proposal. Prefer the earliest on a tie.
        winner = max(
            range(len(attempts)),
            key=lambda i: (
                attempts[i]["trade"]["feasible"],
                attempts[i]["score"],
                attempts[i]["legal"],
            ),
        )
        last = attempts[winner]
        extra["selected"] = winner + 1
    else:
        last = attempts[-1] if attempts else {}
    return plain(
        dict(
            case=key,
            mode=mode,
            error=error,
            usage=usage,
            attempts=attempts,
            legal=not error and last.get("legal", False),
            passed=not error and last.get("passed", False),
            score=0 if error else last.get("score", 0),
            **extra,
        )
    )


def aggregate(rows, modes=MODES):
    stats = {}
    for mode in modes:
        items = [r for r in rows if r["mode"] == mode]
        if not items:
            continue
        stats[mode] = dict(
            tasks=len(items),
            passed=sum(r["passed"] for r in items),
            legal=sum(r["legal"] for r in items),
            first_pass=sum(r["passed"] and len(r["attempts"]) == 1 for r in items),
            errors=sum(bool(r["error"]) for r in items),
            attempts=sum(len(r["attempts"]) for r in items),
            mean_score=round(mean(r["score"] for r in items), 3),
        )
    return stats


def load_replay(path, *, data=None):
    try:
        if data is None:
            data = json.loads(path.read_bytes())
        if (
            data["dataset"]
            not in (DATASET, "placement-0.5.5", "placement-0.5.4", "placement-0.5.3")
            or data["source"] != SOURCES["stm32"]["commit"]
        ):
            raise ValueError("Expected pinned placement evidence")
        rows = data["cases"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= len(MODES) * len(TASKS):
            raise ValueError("Unexpected result count")
        prior = {}
        for row in rows:
            key, mode = row["case"], row["mode"]
            if key not in TASKS or mode not in MODES or mode in prior.get(key, {}):
                raise ValueError("Invalid or duplicate placement case")
            attempts = row["attempts"]
            if row["error"] or not isinstance(attempts, list) or not 1 <= len(attempts) <= LIMIT:
                raise ValueError("Expected completed runs within budget")
            if data["dataset"] != DATASET and key in TRADE:
                raise ValueError("Unexpected multi-objective layout for legacy data")
            if data["dataset"] in ("placement-0.5.3", "placement-0.5.4") and key in JOINT:
                raise ValueError("Unexpected joint layout for legacy data")
            if data["dataset"] == "placement-0.5.3" and (mode in COOPERATIVE or key == "P5"):
                raise ValueError("Unexpected legacy task")
            for i, a in enumerate(attempts):
                if mode in COOPERATIVE:
                    goal_type = goal_model(key)
                    goal = goal_type.model_validate(a["goal"])
                    if key in JOINT or key in TRADE:
                        goal.check(TASKS[key].refs)
                    if not i and goal.scope != "global":
                        raise ValueError("First search must be global")
                elif "goal" in a:
                    raise ValueError("Unexpected solver goal")
                Plan.model_validate(a["plan"]).check(TASKS[key])
            prior.setdefault(key, {})[mode] = row
        if not isinstance(data["inputs"], dict) or set(prior) != set(data["inputs"]):
            raise ValueError("Missing or unused placement inputs")
        if aggregate(rows) != data["metrics"]:
            raise ValueError("Placement totals disagree with the cases")
        return prior, data["inputs"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed placement evidence") from exc


def replay(problem, folder, prior):
    attempts = []
    for i, a in enumerate(prior["attempts"], 1):
        if attempts and attempts[-1]["passed"]:
            raise ValueError("Extra placement after passing")
        dest = folder / f"{i:02}"
        if prior["mode"] in COOPERATIVE:
            goal_type = goal_model(problem.task.id)
            attempts.append(
                submit_goal(problem, dest, goal_type.model_validate(a["goal"]), attempts)
            )
        else:
            attempts.append(problem.submit(dest, Plan.model_validate(a["plan"])))
    row = result(problem.task.id, prior["mode"], attempts)
    row["match"] = all(v == prior.get(k) for k, v in row.items() if k != "usage")
    return row


async def run(args, archive=None):
    from . import transfer

    if args.action == "transfer":
        return await transfer.run(args)
    if args.action == "replay":
        if archive is None:
            archive = json.loads(args.summary.read_bytes())
        if isinstance(archive, dict) and archive.get("dataset") == transfer.DATASET:
            return await transfer.run(args, archive)
    prior, expected = (
        load_replay(args.summary, data=archive) if args.action == "replay" else ({}, {})
    )
    tasks = [TASKS[k] for k in (prior or dict.fromkeys(args.case) or TASKS)]
    if args.action == "list":
        for t in tasks:
            print(f"{t.id} · {t.title} · {t.prompt}")
        return 0
    modes, model = select_policies(args, MODES, LIVE)
    data = dict(
        dataset=DATASET,
        source=SOURCES["stm32"]["commit"],
        action=args.action,
        kicad=kicad_version(),
        model=(args.model or DEFAULT_MODEL) if model else None,
        inputs={},
        cases=[],
    )
    root = workspace(args.out)
    source, opens = prepare_board(root, args.cache)
    for task in tasks:
        key = task.id
        problem = Problem(root / key, task, source, opens)
        data["inputs"][key] = problem.evidence()
        if key == "P4":
            data["inputs"][key]["skew"] = plain(problem.extra_control(root / key / "skew"))
        if args.action == "verify":
            checkpoint(root, data, aggregate)
            print(f"{key} · reference meets hard limits, legal displaced input failed", flush=True)
            continue
        for mode in prior.get(key, modes):
            folder = root / key / mode
            folder.mkdir(parents=True)
            if prior:
                row = replay(problem, folder, prior[key][mode])
                row["match"] &= data["inputs"][key] == expected[key]
            else:
                outcome = await execute(folder, problem, mode, model if mode in LIVE else None)
                row = result(key, mode, *outcome)
            data["cases"].append(row)
            checkpoint(root, data, aggregate)
            print(
                f"{key} · {mode} · {len(row['attempts'])} attempts · {row['score']} points"
                + (f" · {row['error']}" if row["error"] else ""),
                flush=True,
            )
    if args.action == "verify":
        return 0
    from .report import render

    render(root, data)
    print(f"Report: {(root / 'index.html').as_uri()}")
    if prior:
        matched = sum(row["match"] for row in data["cases"])
        print(f"Matched {matched}/{len(data['cases'])} placements")
        return int(matched != len(data["cases"]))
    return 2 if any(r["error"] for r in data["cases"]) else 0


def main(args):
    from . import study

    if args.action in ("calibrate", "solve"):
        from . import calibration

        return calibration.main(args)
    if args.action == "study":
        return study.run(args)
    archive = None
    if args.action in ("analyze", "replay"):
        archive = json.loads(args.summary.read_bytes())
        if args.action == "analyze" or (isinstance(archive, dict) and "protocol" in archive):
            return study.review(args, archive)
    return asyncio.run(run(args, archive))
