"""Run and audit paired solver comparisons on matched, fixed placement probes."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

from ...benchmark.runner import workspace
from ...board import read_board
from ...trial import kicad_version
from ..report import render
from ..runner import write
from . import (
    aspect,
    bilateral,
    clearance,
    coupling,
    cross,
    margin,
    midi,
    persistence,
    recall,
    recovery,
    redirect,
    refine,
    restart,
    safeguard,
    search,
    sizes,
    study,
    thermo,
    translate,
)
from .orders import LIMIT, Proposal, Sites
from .planner import feedback, measure, probe, won
from .protocols import (
    ACTIONS,
    ALL_PAIRS,
    ASPECT,
    BILATERAL,
    COUPLING,
    FIXTURE_SIZES,
    HOLDOUT,
    PERSISTENCE,
    PROTOCOL,
    RECALL,
    REDIRECT,
    REFINE,
    RESTART,
    SAFEGUARD,
    THERMOSTAT,
    TRANSLATE,
    TRANSVERSE,
    registry,
)
from .report import audit_trial, audit_view, passed, require
from .runner import export, replay_case

ARMS = ("exact", "margin")
EXTENDED = (
    SAFEGUARD,
    RECALL,
    COUPLING,
    HOLDOUT,
    TRANSLATE,
    BILATERAL,
    THERMOSTAT,
    PERSISTENCE,
    FIXTURE_SIZES,
    REDIRECT,
    ASPECT,
    TRANSVERSE,
)
POLICIES = {
    TRANSVERSE: ("redirect", "transverse"),
    ASPECT: ("persistence", "redirect"),
    REDIRECT: ("persistence", "redirect"),
    FIXTURE_SIZES: ("bilateral", "persistence"),
    PERSISTENCE: ("bilateral", "persistence"),
    THERMOSTAT: ("translate", "bilateral"),
    BILATERAL: ("translate", "bilateral"),
    TRANSLATE: ("coupling", "translate"),
    HOLDOUT: ("margin", "coupling"),
    COUPLING: ("recall", "coupling"),
    RECALL: ("safeguard", "recall"),
    SAFEGUARD: ("refine", "safeguard"),
    PROTOCOL: ARMS,
    RESTART: ("margin", "restart"),
    REFINE: ("restart", "refine"),
}
MODULES = {
    PERSISTENCE: (
        margin,
        restart,
        refine,
        safeguard,
        recall,
        coupling,
        midi,
        thermo,
        translate,
        bilateral,
        persistence,
    ),
    THERMOSTAT: (
        margin,
        restart,
        refine,
        safeguard,
        recall,
        coupling,
        translate,
        bilateral,
        thermo,
    ),
    BILATERAL: (margin, restart, refine, safeguard, recall, coupling, midi, translate, bilateral),
    TRANSLATE: (margin, restart, refine, safeguard, recall, coupling, midi, translate),
    HOLDOUT: (margin, restart, refine, safeguard, recall, coupling, midi),
    COUPLING: (margin, restart, refine, safeguard, recall, coupling),
    RECALL: (margin, restart, refine, safeguard, recall),
    SAFEGUARD: (margin, restart, refine, safeguard),
    PROTOCOL: (margin,),
    RESTART: (margin, restart),
    REFINE: (margin, restart, refine),
}
MODULES[FIXTURE_SIZES] = (*MODULES[PERSISTENCE], sizes)
MODULES[REDIRECT] = (*MODULES[FIXTURE_SIZES], cross, redirect)
MODULES[ASPECT] = (*MODULES[REDIRECT], aspect)
MODULES[TRANSVERSE] = (*MODULES[ASPECT], clearance)


def design(keys, protocol=PROTOCOL):
    base = recovery.design(keys)
    return dict(
        cases=keys,
        arms=list(POLICIES[protocol]),
        goals=list(study.GOALS),
        anchors=[list(p) for p in margin.CORNERS],
        parts=["a", "b"],
        **(dict(axial_centres=[list(x) for x in safeguard.AXES]) if protocol in EXTENDED else {}),
        limits=dict(probes=1, pairs=6, submissions=LIMIT),
        policy_files=base["policy_files"],
        fallback=base["fallback"],
        **{
            module.__name__.rsplit(".", 1)[-1]: sha256(
                Path(module.__file__).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            for module in MODULES[protocol]
        },
    )


def schedule(view, protocol=PROTOCOL):
    for goal in study.GOALS:
        yield search.shortlist(view, goal)
    yield from margin.locations(view)
    if protocol in EXTENDED:
        yield from safeguard.locations(view)


def sites(plan):
    return [dict(a=c["a"], b=c["b"]) for c in plan["choices"]]


def decision(view, batch, arm, history):
    if arm == "transverse":
        return clearance.change(view, batch, history) or decision(view, batch, "redirect", history)
    if arm == "redirect":
        return redirect.turn(view, batch, history) or decision(view, batch, "persistence", history)
    if arm == "persistence":
        return persistence.escape(view, batch, history) or decision(
            view, batch, "bilateral", history
        )
    if arm == "bilateral":
        return bilateral.move(view, batch, history) or decision(view, batch, "coupling", history)
    if arm == "translate":
        return translate.compact(view, batch, history) or decision(view, batch, "coupling", history)
    if arm == "coupling":
        return coupling.joint(view, batch, history) or decision(view, batch, "recall", history)
    if arm == "recall":
        original = decision(view, batch, "safeguard", history)
        return recall.revise(view, batch, history, original)
    if not history:
        return margin.choose(view, batch, "exact" if arm == "exact" else "margin")
    if arm in ("refine", "safeguard"):
        revision = refine.refinement(view, batch, history)
        if revision:
            return (
                safeguard.checked_revision(view, batch, history, revision)
                if arm == "safeguard"
                else revision
            )
    if arm in ("restart", "refine", "safeguard"):
        alternative = restart.alternative(view, batch, history)
        if alternative:
            return alternative
    hint = search.next_hint(view, batch, history)
    return hint["proposal"] if hint else None


def session(folder, key, view, plan, arm):
    """Run both policies separately. Only public data crosses the decision boundary."""
    folder.mkdir(parents=True)
    order = ALL_PAIRS[key]
    before = folder.parents[1] / "before.kicad_pcb"
    board = read_board(before)
    positions = sites(plan)
    reply = probe(board, order, [Sites.model_validate(p) for p in positions])
    batch = dict(sites=positions, reply=reply, search=plan)
    write(folder / "probe.json", batch)
    history = []
    trials = []
    for i in range(1, LIMIT + 1):
        action = decision(view, batch, arm, history)
        if action is None:
            break
        p = Proposal.model_validate(action)
        trial = measure(board, before, order, folder / f"{i:02}", p)
        trials.append(trial)
        history.append((action, feedback(trial, LIMIT - i)))
        if won(trial):
            break
    row = dict(arm=arm, probes=[batch], attempts=trials, replies=[r for _, r in history])
    write(folder / "result.json", row)
    print(key, folder.parent.name, arm, len(trials), passed(row), flush=True)
    return row


def run(root, args):
    protocol = ACTIONS[args.action]
    keys = list(dict.fromkeys(args.cases or registry(protocol)))
    data = dict(protocol=protocol, kicad=kicad_version(), design=design(keys, protocol), cases={})
    for k in keys:
        _, view = export(root / k, ALL_PAIRS[k], args.cache)
        data["cases"][k] = dict(view=view, rows=[])
    write(root / "design.json", data)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        jobs = [
            (k, pool.submit(session, root / k / f"p{i:02}" / arm, k, c["view"], plan, arm))
            for k, c in data["cases"].items()
            for i, plan in enumerate(schedule(c["view"], protocol), 1)
            for arm in POLICIES[protocol]
        ]
        for key, job in jobs:
            data["cases"][key]["rows"].append(job.result())
    write(root / "summary.json", data)
    return data


def validate(row, view, plan, arm):
    order = ALL_PAIRS[view["order"]["id"]]
    require(row["arm"] == arm, "paired solver arm")
    (batch,) = row["probes"]
    require(batch["search"] == plan and batch["sites"] == sites(plan), "generated sites")
    issues = batch["reply"]["placement_problems"]
    require(
        len(issues) == len(batch["sites"]) == 6 and all(isinstance(p, dict) for p in issues),
        "one six-site probe",
    )
    history = []
    seen = set()
    for i, (t, r) in enumerate(zip(row["attempts"], row["replies"], strict=True), 1):
        require(i <= LIMIT and (not history or history[-1][1]["remaining"]), "submission limit")
        p = decision(view, batch, arm, history)
        require(p and p == t["proposal"], "policy decision")
        code = Proposal.model_validate(p).model_dump_json()
        require(code not in seen, "duplicate")
        seen.add(code)
        audit_trial(t, view, order)
        require(r == feedback(t, LIMIT - i), "measurement")
        history.append((p, r))
    if not history or history[-1][1]["remaining"]:
        require(decision(view, batch, arm, history) is None, "early stop")


def first(row):
    return row["attempts"][0]["proposal"] if row["attempts"] else None


def pair_stats(key, i, view, rows):
    a, b = rows
    require(a["probes"] == b["probes"], "paired inputs")
    batch = a["probes"][0]
    issues = batch["reply"]["placement_problems"]
    risks = margin.edges(view, batch)
    changed = first(a) != first(b)
    divergence = {}
    if b["arm"] != "margin":
        require(not changed, "restart changed initial decision")
        at = next(
            (
                n
                for n, (x, y) in enumerate(zip(a["attempts"], b["attempts"], strict=False), 1)
                if x["proposal"] != y["proposal"]
            ),
            None,
        )
        if at is None and len(a["attempts"]) != len(b["attempts"]):
            at = min(len(a["attempts"]), len(b["attempts"])) + 1
        divergence = dict(diverged_at=at)
        if b["arm"] in ("persistence", "redirect", "transverse"):
            history = []
            escapes = []
            for n, (trial, reply) in enumerate(zip(b["attempts"], b["replies"], strict=True), 1):
                if move := persistence.escape(view, batch, history):
                    require(trial["proposal"] == move, "escape proposal")
                    escapes.append(
                        dict(
                            submission=n,
                            offset=move["a"],
                            contacts=persistence.evidence(view, history),
                        )
                    )
                history.append((trial["proposal"], reply))
            divergence["escapes"] = escapes
            if b["arm"] in ("redirect", "transverse"):
                turn = None
                if len(history) == LIMIT and (p := redirect.turn(view, batch, history[:-1])):
                    require(history[-1][0] == p, "equal-distance turn")
                    turn = dict(
                        submission=LIMIT,
                        previous=history[-2][0]["a"],
                        offset=p["a"],
                        hits=history[-2][1]["problems"]["overlaps"],
                    )
                divergence["turn"] = turn
                if b["arm"] == "transverse":
                    delta = None
                    if len(history) == LIMIT and (p := clearance.change(view, batch, history[:-1])):
                        require(turn is None and history[-1][0] == p, "transverse move")
                        delta = dict(
                            submission=LIMIT,
                            previous=history[-2][0]["a"],
                            offset=p["a"],
                            conflicts=history[-2][1]["problems"]["pad_clearance"],
                        )
                    divergence["axis_change"] = delta
        if b["arm"] == "coupling":
            events = []
            history = []
            for n, (trial, r) in enumerate(zip(b["attempts"], b["replies"], strict=True), 1):
                history.append((trial["proposal"], r))
                if event := coupling.response(history):
                    events.append(dict(after=n, **event))
            divergence["responses"] = events
        if b["arm"] in ("translate", "bilateral"):
            history = []
            steps = []
            for n, (t, r) in enumerate(zip(b["attempts"], b["replies"], strict=True), 1):
                moved = translate.compact(view, batch, history)
                if moved:
                    steps.append(
                        dict(
                            submission=n,
                            offset=moved["a"],
                            **(
                                dict(movers=bilateral.involved(view, history))
                                if b["arm"] == "bilateral"
                                else {}
                            ),
                            hits=[
                                list(p) for p in sorted(translate.repeated(view, batch, history))
                            ],
                        )
                    )
                history.append((t["proposal"], r))
            divergence["translations"] = steps
        prefix = (at - 1) if at else len(a["attempts"])
        require(a["attempts"][:prefix] == b["attempts"][:prefix], "common prefix")
    elif not changed:
        require(a["attempts"] == b["attempts"], "same action changed downstream")

    def result(row):
        return dict(
            passed=passed(row),
            attempts=len(row["attempts"]),
            graded=sum(t["grade"] is not None for t in row["attempts"]),
            first=bool(row["attempts"] and won(row["attempts"][0])),
            placements=sum(r["stage"] == "placement" for r in row["replies"]),
        )

    return dict(
        case=key,
        index=i,
        split="original"
        if "goal" in batch["search"]
        else "axial"
        if tuple(batch["search"]["center"]) in safeguard.AXES
        else "local",
        blocked=all(issues),
        changed=changed,
        **divergence,
        edges=[dict(part="ab"[part], offset=list(pos)) for part, pos in sorted(risks)],
        **{row["arm"]: result(row) for row in rows},
    )


def summarize(pairs, arms=ARMS):
    base, test = arms
    shared = [p for p in pairs if p[base]["passed"] and p[test]["passed"]]

    def counts(arm):
        return {
            k: sum(p[arm][k] for p in pairs)
            for k in ("passed", "attempts", "graded", "first", "placements")
        }

    return dict(
        n=len(pairs),
        blocked=sum(p["blocked"] for p in pairs),
        changed=sum(p["changed"] for p in pairs),
        both=len(shared),
        **(
            dict(diverged=sum(p["diverged_at"] is not None for p in pairs))
            if test != "margin"
            else {}
        ),
        gained=sum(p[test]["passed"] and not p[base]["passed"] for p in pairs),
        lost=sum(p[base]["passed"] and not p[test]["passed"] for p in pairs),
        neither=sum(not (p[base]["passed"] or p[test]["passed"]) for p in pairs),
        saved_on_shared=sum(p[base]["attempts"] - p[test]["attempts"] for p in shared),
        **{arm: counts(arm) for arm in arms},
    )


def audit_board(key, case, protocol):
    """Recompute one board independently, without shared mutable or cached decisions."""
    groups = []
    arms = POLICIES[protocol]
    view = case["view"]
    audit_view(view, ALL_PAIRS[key])
    records = iter(case["rows"])
    for i, plan in enumerate(schedule(view, protocol), 1):
        rows = []
        for arm in arms:
            r = next(records)
            validate(r, view, plan, arm)
            rows.append(r)
        groups.append(pair_stats(key, i, view, rows))
    require(not list(records), "unexpected session")
    return groups


def audit(data, *, jobs=1):
    try:
        keys = data["design"]["cases"]
        protocol = data["protocol"]
        require(
            protocol in POLICIES
            and keys
            and len(keys) == len(set(keys))
            and set(keys) == set(data["cases"]) <= set(registry(protocol))
            and data["design"] == design(keys, protocol),
            "paired solver design",
        )
        arms = POLICIES[protocol]
        require(type(jobs) is int and 1 <= jobs <= 4, "audit worker count")
        groups = []
        if jobs == 1 or len(keys) == 1:
            for key in keys:
                groups.extend(audit_board(key, data["cases"][key], protocol))
        else:
            with ProcessPoolExecutor(max_workers=min(jobs, len(keys))) as pool:
                pending = [
                    pool.submit(audit_board, key, data["cases"][key], protocol) for key in keys
                ]
                # Consume in manifest order even if a later board finishes first.
                for job in pending:
                    groups.extend(job.result())
        return dict(
            groups=groups,
            totals=summarize(groups, arms),
            splits={
                s: summarize([p for p in groups if p["split"] == s], arms)
                for s in (
                    ("original", "local", "axial")
                    if protocol in EXTENDED
                    else ("original", "local")
                )
            },
            **(
                dict(
                    cohorts={
                        name: summarize([g for g in groups if g["case"] in cases], arms)
                        for name, cases in [("known", sizes.SIZES), ("new", cross.MIDPOINTS)]
                    }
                )
                if protocol == REDIRECT
                else {}
            ),
            boards={k: summarize([p for p in groups if p["case"] == k], arms) for k in keys},
        )
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError, StopIteration) as exc:
        raise ValueError("Malformed paired solver archive") from exc


def main(args, prior):
    root = workspace(args.out)
    data = prior or run(root, args)
    stats = audit(data, jobs=args.jobs if args.action in ACTIONS else args.audit_jobs)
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
    render(root, dict(**data, stats=stats), stats, "stress.html")
    return 0
