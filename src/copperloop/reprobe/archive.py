"""One denominator per start, plus a second independent repeat as a reproducibility check."""

from ..blind.workorder import canonical, digest, parse
from ..intake.cohort import sha
from ..transferlab import originals
from ..transferlab.contract import JOBS, need
from . import contract as c
from . import inventory, study, verification

POLICY = "e0fb32e5e5b07109d35557bc57f8146aece0cba3e7035fab23a6f487235e3567"
RESULTS = "db89fe0e6b3265113fb8fa6a24bc686ef1a4e56af4b0207a63e1525a15c8fb71"


def pinned(folder):
    need(study.lock(folder) == POLICY, "policy")
    return POLICY


def row(order, bound, trial, assemblies, flights):
    result = dict(
        status="unresolved",
        action="unresolved",
        clock_change=False,
        parts=0,
        edits=[],
        optimal=False,
        work=None,
        channels=None,
        schedule=None,
        max_error=None,
        max_kick=None,
    )
    if "issue" in trial:
        return result | dict(issue="runtime_error")
    answer = trial["submission"]
    result.update(work=answer["work"]["used"])
    if answer["status"] == "budget":
        return result | dict(issue="budget_exhausted")
    if answer["status"] == "review":
        return result | dict(status="review", action="review")
    values, schedule = answer["channels"], answer["schedule"]
    cost = c.applied(order, values, schedule)
    identity = c.label(order["job"], values)
    key = c.flight(order, values, schedule)
    test = flights[key]
    stage = test["status"]
    success = stage == "pass"
    if success:
        need(bound["optimal"] is not None and list(cost) >= bound["optimal"], "dominated_oracle")
    result.update(
        channels=values,
        schedule=schedule,
        parts=cost[0],
        clock_change=cost[1],
        status=stage if stage in ("pass", "failed", "unresolved") else "failed",
        reason=stage,
        optimal=success and list(cost) == bound["optimal"],
        action=c.action(cost),
        edits=assemblies[identity]["change"]["scope"]["changes"],
        assembly=identity,
        flight=key,
        max_error=test.get("max_error"),
        max_kick=test.get("max_kick"),
    )
    return result


def aggregate(rows, tasks, arm):
    group = {k: items[arm] for k, items in rows.items()}
    accepted = {k: t for k, t in group.items() if t["status"] == "pass"}
    reviewed = {k for k, t in group.items() if t["status"] == "review"}
    return dict(
        passed=len(accepted),
        failed=sum(t["status"] == "failed" for t in group.values()),
        unresolved=sum(t["status"] == "unresolved" for t in group.values()),
        review=len(reviewed),
        correct_review=sum(tasks[k]["valid"] == 0 for k in reviewed),
        optimal=sum(t["optimal"] for t in accepted.values()),
        healthy_kept=sum(
            tasks[k]["action"] == "keep" and t["action"] == "keep" for k, t in accepted.items()
        ),
        parts=sum(t["parts"] for t in accepted.values()),
        clocks=sum(t["clock_change"] for t in accepted.values()),
        work=sum(t["work"] or 0 for t in group.values()),
        runtime_errors=sum(t.get("issue") == "runtime_error" for t in group.values()),
        budget_exhausted=sum(t.get("issue") == "budget_exhausted" for t in group.values()),
    )


def compare(folder, first, second):
    pinned(folder)
    need(canonical(first) == canonical(second), "unconfirmed_repeat")
    previous = c.archive_data(folder)
    plans = c.assignments(previous)
    orders = c.orders(plans)
    need(
        set(first) == {"orders", "image", "guest", "sources", "policy", "decisions", "assemblies"}
        and first["policy"] == POLICY
        and canonical(first["orders"]) == canonical(orders)
        and first["sources"] == previous["sources"]
        and first["image"] == previous["image"],
        "lineage",
    )
    for key in ("image", "guest"):
        value = first[key]
        need(type(value) is str and value.startswith("sha256:") and sha(value[7:]), "runtime")
    decisions = first["decisions"]
    verification.choices(orders, decisions)
    roster = study.roster(orders, decisions)
    assemblies = first["assemblies"]
    refs = originals.references(folder.parent)
    flights = verification.measurements(previous, refs, plans, roster, assemblies)
    oracle = inventory.bounds(orders)
    tasks = oracle["tasks"]
    rows = {
        k: {
            arm: row(order, tasks[k], decisions[k + "-" + arm], assemblies, flights)
            for arm in c.ARMS
        }
        for k, order in orders.items()
    }
    arms = {arm: aggregate(rows, tasks, arm) for arm in c.ARMS}
    totals = dict(
        identical=True,
        batches=2,
        per_batch=True,
        boards=len(refs),
        families=len(oracle["tables"]),
        jobs=len(JOBS),
        starts=len(rows),
        feasible=sum(t["valid"] > 0 for t in tasks.values()),
        healthy=sum(t["action"] == "keep" for t in tasks.values()),
        decisions=len(decisions),
        assemblies=len(assemblies),
        flights=len(flights),
        transients=sum(t.get("simulations", 0) for t in flights.values()),
        trials=sum(t.get("trials", 0) for t in flights.values()),
        max_difference=max((t.get("max_difference") or 0 for t in flights.values()), default=None),
        arms=arms,
        model_calls=0,
        complete=not any(r["unresolved"] for r in arms.values()),
    )
    return dict(totals=totals, orders=orders, bounds=oracle, rows=rows, flights=flights)


def retained(folder):
    pinned(folder)
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == spec,
        "retained_files",
    )
    return raw


def load(folder):
    raw = retained(folder)
    report = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(report) == raw["summary.json"], "retained_totals")
    return report
