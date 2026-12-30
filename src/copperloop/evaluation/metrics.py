"""Aggregate and validate scheduled model-evaluation sessions.

The harness owns scheduling and execution.  This module only checks the row
contract and computes the common board-macro statistics from recorded rows.
"""

from math import fsum, isfinite

SPLITS = ("development", "holdout")
ARMS = ("naive", "solver", "agent", "hybrid")
CONTROL_ARMS = ("naive", "solver")
TRIAL_ARMS = ("agent", "hybrid")
REGIMES = ("direct", "mcp")
STATUSES = ("passed", "runtime_error", "budget_exhausted")
OUTCOMES = (
    "passed",
    "topology",
    "base_failed",
    "no_ground",
    "projection",
    "unmeasurable",
    "invalid",
)


def _require(condition, message):
    if not condition:
        raise ValueError(f"Invalid evaluation rows: {message}")


def _text(row, key, index):
    value = row.get(key)
    _require(
        isinstance(value, str) and bool(value),
        f"row {index} field {key!r} must be a non-empty string",
    )
    return value


def _count(value, name, index, maximum=None):
    _require(
        type(value) is int and value >= 0 and (maximum is None or value <= maximum),
        f"row {index} field {name!r} must be an integer in range",
    )
    return value


def _seconds(value, index):
    _require(
        type(value) in (int, float) and isfinite(value) and value >= 0,
        f"row {index} field 'elapsed_s' must be a finite non-negative number",
    )
    return float(value)


def _mean(values):
    return fsum(values) / len(values)


def _totals(rows):
    outcomes = dict.fromkeys(OUTCOMES, 0)
    elapsed = []
    input_tokens = 0
    output_tokens = 0
    passed = 0
    runtime_errors = 0
    budget_exhausted = 0
    for row in rows:
        input_tokens += row["input_tokens"]
        output_tokens += row["output_tokens"]
        elapsed.append(row["elapsed_s"])
        for outcome in row["outcomes"]:
            outcomes[outcome] += 1
        status = row["status"]
        if status == "passed":
            passed += 1
        elif status == "runtime_error":
            runtime_errors += 1
        else:
            budget_exhausted += 1
    return dict(
        sessions=len(rows),
        passed=passed,
        runtime_errors=runtime_errors,
        budget_exhausted=budget_exhausted,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        elapsed_s=fsum(elapsed),
        outcomes=outcomes,
    )


def _normalize(rows, k):
    _require(isinstance(rows, list), "rows must be a list")
    _require(type(k) is int and k >= 1, "k must be a positive integer")
    normalized = []
    seen = set()
    task_meta = {}
    project_split = {}
    for index, row in enumerate(rows):
        _require(isinstance(row, dict), f"row {index} must be a dict")
        task = _text(row, "task", index)
        project = _text(row, "project", index)
        split = _text(row, "split", index)
        arm = _text(row, "arm", index)
        regime = _text(row, "regime", index)
        provider = _text(row, "provider", index)
        model = _text(row, "model", index)
        api_protocol = _text(row, "api_protocol", index)
        reasoning_effort = _text(row, "reasoning_effort", index)
        _require(split in SPLITS, f"row {index} has invalid split {split!r}")
        _require(arm in ARMS, f"row {index} has invalid arm {arm!r}")
        _require(regime in REGIMES, f"row {index} has invalid regime {regime!r}")
        repeat = row.get("repeat")
        _require(
            type(repeat) is int and repeat >= 1,
            f"row {index} field 'repeat' must be a positive integer",
        )
        if arm in CONTROL_ARMS:
            _require(
                repeat == 1,
                f"row {index}: control arm {arm!r} must use repeat 1 only",
            )
        else:
            _require(repeat <= k, f"row {index}: repeat exceeds k={k}")
        status = row.get("status")
        _require(
            isinstance(status, str) and status in STATUSES,
            f"row {index} has invalid status {status!r}",
        )
        input_tokens = _count(row.get("input_tokens"), "input_tokens", index)
        output_tokens = _count(row.get("output_tokens"), "output_tokens", index)
        elapsed_s = _seconds(row.get("elapsed_s"), index)
        submissions = _count(row.get("submissions"), "submissions", index, maximum=4)
        attempts = row.get("attempts")
        _require(isinstance(attempts, list), f"row {index} field 'attempts' must be a list")
        _require(
            len(attempts) == submissions,
            f"row {index}: submissions does not match attempts length",
        )
        attempt_outcomes = []
        for number, attempt in enumerate(attempts):
            _require(
                isinstance(attempt, dict),
                f"row {index} attempt {number} must be a dict",
            )
            passed = attempt.get("passed")
            outcome = attempt.get("outcome")
            _require(
                type(passed) is bool,
                f"row {index} attempt {number} field 'passed' must be bool",
            )
            _require(
                isinstance(outcome, str) and outcome in OUTCOMES,
                f"row {index} attempt {number} has invalid outcome {outcome!r}",
            )
            _require(
                (outcome == "passed") == passed,
                f"row {index} attempt {number}: passed and outcome disagree",
            )
            if passed:
                _require(
                    number == len(attempts) - 1,
                    f"row {index}: success must stop the session at the final attempt",
                )
            attempt_outcomes.append(outcome)
        if status == "passed":
            _require(
                bool(attempts) and attempts[-1]["passed"],
                f"row {index}: passed status requires a final passed attempt",
            )
        else:
            _require(
                not attempts or not attempts[-1]["passed"],
                f"row {index}: non-passed status contradicts final passed attempt",
            )
        task_key = (project, split)
        if task in task_meta:
            _require(
                task_meta[task] == task_key,
                f"task {task!r} has inconsistent project or split",
            )
        else:
            task_meta[task] = task_key
        if project in project_split:
            _require(
                project_split[project] == split,
                f"project {project!r} overlaps development and holdout",
            )
        else:
            project_split[project] = split
        identity = (
            provider,
            model,
            api_protocol,
            reasoning_effort,
            arm,
            regime,
            split,
            task,
            repeat,
        )
        _require(identity not in seen, f"duplicate session for task {task!r} repeat {repeat}")
        seen.add(identity)
        normalized.append(
            dict(
                task=task,
                project=project,
                split=split,
                arm=arm,
                regime=regime,
                provider=provider,
                model=model,
                api_protocol=api_protocol,
                reasoning_effort=reasoning_effort,
                repeat=repeat,
                status=status,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                elapsed_s=elapsed_s,
                outcomes=attempt_outcomes,
            )
        )
    return normalized


def _group(gkey, rows, k):
    provider, model, api_protocol, reasoning_effort, arm, regime, split = gkey
    by_task = {}
    for row in rows:
        by_task.setdefault(row["task"], []).append(row)
    task_sets = {}
    for task, task_rows in by_task.items():
        repeats = {row["repeat"] for row in task_rows}
        if arm in CONTROL_ARMS:
            _require(repeats == {1}, f"task {task!r}: duplicate or missing control session")
        else:
            _require(
                repeats == set(range(1, k + 1)),
                f"task {task!r}: missing repeats for k={k}",
            )
        task_sets[task] = sorted(repeats)
    tasks = {}
    for task, task_rows in by_task.items():
        passed = sum(row["status"] == "passed" for row in task_rows)
        count = len(task_rows)
        tasks[task] = dict(
            task=task,
            project=task_rows[0]["project"],
            sessions=count,
            passed=passed,
            pass_at_1=passed / count,
            pass_at_k=1.0 if passed > 0 else 0.0,
            pass_all=1.0 if passed == count else 0.0,
            failed=passed == 0,
        )
    by_project = {}
    for info in tasks.values():
        by_project.setdefault(info["project"], []).append(info)
    boards = []
    for project in sorted(by_project):
        infos = sorted(by_project[project], key=lambda item: item["task"])
        board_rows = [row for row in rows if row["project"] == project]
        totals = _totals(board_rows)
        board = dict(
            project=project,
            split=split,
            tasks=len(infos),
            sessions=totals["sessions"],
            passed=totals["passed"],
            failed_tasks=sum(info["failed"] for info in infos),
            runtime_errors=totals["runtime_errors"],
            budget_exhausted=totals["budget_exhausted"],
            input_tokens=totals["input_tokens"],
            output_tokens=totals["output_tokens"],
            total_tokens=totals["total_tokens"],
            elapsed_s=totals["elapsed_s"],
            outcomes=totals["outcomes"],
            **{
                "pass@1": _mean([info["pass_at_1"] for info in infos]),
                "pass@k": _mean([info["pass_at_k"] for info in infos]),
                "pass^k": _mean([info["pass_all"] for info in infos]),
            },
        )
        boards.append(board)
    totals = _totals(rows)
    sessions = totals["sessions"]
    tokens_per_session = totals["total_tokens"] / sessions
    latency_s_per_session = totals["elapsed_s"] / sessions
    group = dict(
        provider=provider,
        model=model,
        api_protocol=api_protocol,
        reasoning_effort=reasoning_effort,
        arm=arm,
        regime=regime,
        split=split,
        sessions=sessions,
        tasks=len(tasks),
        passed=totals["passed"],
        failed_tasks=sum(info["failed"] for info in tasks.values()),
        runtime_errors=totals["runtime_errors"],
        budget_exhausted=totals["budget_exhausted"],
        input_tokens=totals["input_tokens"],
        output_tokens=totals["output_tokens"],
        total_tokens=totals["total_tokens"],
        elapsed_s=totals["elapsed_s"],
        outcomes=totals["outcomes"],
        **{
            "pass@1": _mean([board["pass@1"] for board in boards]),
            "pass@k": _mean([board["pass@k"] for board in boards]),
            "pass^k": _mean([board["pass^k"] for board in boards]),
        },
        tokens_per_session=tokens_per_session,
        latency_s_per_session=latency_s_per_session,
        mean_tokens_per_session=tokens_per_session,
        mean_latency_s_per_session=latency_s_per_session,
        boards=boards,
    )
    return group, set(tasks)


def _paired(groups, group_tasks):
    lookup = {}
    for gkey, group in groups.items():
        base = gkey[:5] + (gkey[6],)
        lookup.setdefault(base, {})[group["regime"]] = (gkey, group)
    paired = []
    for base in sorted(lookup):
        regimes = lookup[base]
        if "direct" not in regimes or "mcp" not in regimes:
            continue
        direct_key, direct_group = regimes["direct"]
        mcp_key, mcp_group = regimes["mcp"]
        provider, model, api_protocol, reasoning_effort, arm, split = base
        direct_tasks = group_tasks[direct_key]
        mcp_tasks = group_tasks[mcp_key]
        direct_boards = {board["project"]: board for board in direct_group["boards"]}
        mcp_boards = {board["project"]: board for board in mcp_group["boards"]}
        complete = (
            direct_tasks == mcp_tasks
            and set(direct_boards) == set(mcp_boards)
            and all(direct_boards[p]["tasks"] == mcp_boards[p]["tasks"] for p in direct_boards)
        )
        entry = dict(
            provider=provider,
            model=model,
            api_protocol=api_protocol,
            reasoning_effort=reasoning_effort,
            arm=arm,
            split=split,
        )
        if not complete:
            entry.update(
                complete=False,
                reason="incomplete or mismatched task sets",
                direct_tasks=sorted(direct_tasks),
                mcp_tasks=sorted(mcp_tasks),
                **{
                    "direct_pass@1": None,
                    "mcp_pass@1": None,
                    "delta_pass@1": None,
                    "delta": None,
                },
                boards=[],
            )
            paired.append(entry)
            continue
        board_rows = []
        for project in sorted(direct_boards):
            direct = direct_boards[project]
            mcp = mcp_boards[project]
            delta = mcp["pass@1"] - direct["pass@1"]
            board_rows.append(
                dict(
                    project=project,
                    tasks=direct["tasks"],
                    sessions=direct["sessions"],
                    **{
                        "direct_pass@1": direct["pass@1"],
                        "mcp_pass@1": mcp["pass@1"],
                        "delta_pass@1": delta,
                        "delta": delta,
                    },
                )
            )
        delta = _mean([row["delta_pass@1"] for row in board_rows])
        entry.update(
            complete=True,
            reason=None,
            **{
                "direct_pass@1": direct_group["pass@1"],
                "mcp_pass@1": mcp_group["pass@1"],
                "delta_pass@1": delta,
                "delta": delta,
            },
            boards=board_rows,
        )
        paired.append(entry)
    return paired


def summarize(rows: list[dict], k: int) -> dict:
    """Validate rows and return JSON-native per-group and paired statistics.

    Groups are keyed by provider, model, api_protocol, reasoning_effort, arm,
    regime and split.  Per-task pass@1, pass@k (any) and pass^k (all) are
    macro-averaged by task within each project, then equally across projects.
    Paired regime deltas are mcp minus direct on matched boards and tasks.
    """

    normalized = _normalize(rows, k)
    grouped = {}
    for row in normalized:
        gkey = (
            row["provider"],
            row["model"],
            row["api_protocol"],
            row["reasoning_effort"],
            row["arm"],
            row["regime"],
            row["split"],
        )
        grouped.setdefault(gkey, []).append(row)
    groups = {}
    group_tasks = {}
    for gkey in sorted(grouped):
        group, task_ids = _group(gkey, grouped[gkey], k)
        groups[gkey] = group
        group_tasks[gkey] = task_ids
    return dict(
        groups=[groups[key] for key in sorted(groups)],
        paired=_paired(groups, group_tasks),
    )
