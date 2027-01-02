"""Independently audit information access, selected recipients and circuit behavior."""

from ..blind.workorder import canonical, digest, parse
from ..comparator import archive as comparator
from ..comparator import review
from ..lineage import gateway
from ..transferlab.contract import need
from . import contract as c
from . import participant, study

POLICY = "570d8f2bec7769702b6a36934f5f5eda6799d7742e845e7290b04091e766b336"
RESULTS = "87c13a75d035c48ea1adc46b77419021afe79bd3c10f3653c0983c4309cd709e"


def pinned(folder):
    need(study.lock(folder) == POLICY, "dispatch_protocol")
    return POLICY


def context(folder):
    previous = folder.parent / "v62"
    hashes = (previous / "results.lock").read_bytes()
    need(digest(hashes) == comparator.RESULTS, "comparator_ledger")
    raw = (previous / "measurements.json").read_bytes()
    need(digest(raw) == parse(hashes)["measurements.json"], "runtime_identity")
    env = parse(raw)["inputs"]
    grid = parse((previous / "grid.json").read_bytes())
    clash = grid["orders"]["shared_conflict"]
    need(
        clash["passed"] == 0
        and grid["candidate_recipes"] == 3000
        and all(x["individual_passes"] > 0 for x in clash["fixtures"])
        and not set(clash["fixtures"][0]["possible_ru_k"])
        & set(clash["fixtures"][1]["possible_ru_k"]),
        "conflict",
    )
    return dict(policy=POLICY, guest=env["guest"], image=env["image"], parts=study.catalog())


def transcript(world, arm, catalog, trial):
    if "issue" in trial:
        need(set(trial) == {"issue", "trace"} and type(trial["issue"]) is str, "runtime_record")
        return None
    service = c.Service(arm, world["answers"], catalog)
    expected = []

    def ask(name, args):
        answer = service.query(name, args)
        expected.append(
            dict(
                name=name,
                args=args,
                response=digest(canonical(answer)),
                size=len(gateway.wire(answer)),
            )
        )
        return answer

    answer = participant.solve(ask)
    need(
        canonical(trial["queries"]) == canonical(expected)
        and canonical(trial["submission"]) == canonical(answer),
        "replayed_queries",
    )
    public = dict(
        readable=[],
        uid=65532,
        empty=True,
        modules=sorted(study.bundle()),
        package=False,
        project=False,
    )
    need(
        set(trial) == {"environment", "trace", "queries", "submission", "packets"}
        and canonical(public) == canonical(trial["environment"]),
        "visibility",
    )
    n = len(expected)
    p, t = trial["packets"], trial["trace"]
    need(
        type(p) is list
        and len(p) == n + 3
        and p[1] == 0
        and all(type(x) is int and 0 <= x <= gateway.CAP for x in p)
        and t["sent"] == [len(gateway.wire({"mode": "mcp"})), *[x for x in p if x]]
        and len(t["sent"]) == n + 3
        and len(t["received"]) == n + 5
        and all(type(x) is int and 0 < x <= gateway.CAP for x in t["sent"] + t["received"])
        and t["received"][0] == len(gateway.wire(dict(environment=public)))
        and t["received"][-1] == len(gateway.wire(dict(submission=answer))),
        "packets",
    )
    need(
        canonical(t)
        == canonical(
            dict(
                phase="done",
                sent=t["sent"],
                received=t["received"],
                closed=True,
                exit=0,
                attempts=n,
                returned=n,
            )
        ),
        "process",
    )
    return service


def observed(result):
    if result["action"] == "review":
        need(not result["variants"], "empty_review")
        return "review"
    tags = tuple(r["station"] for r in result["variants"])
    need(tags in (("left",), ("eco",), c.STATIONS), "recipients")
    return "split" if len(tags) == 2 else tags[0]


def score(world, arm, catalog, trial, assignment, grades):
    service = transcript(world, arm, catalog, trial)
    if service is None:
        return dict(status="runtime_error", issue=trial["issue"])
    proposal = trial["submission"]
    chosen = observed(proposal)
    required = world["required"]
    missing = [k for k in required if k not in service.seen]
    if world["answers"]["scope"] == "both" and "common" not in service.searches:
        missing.append("common")
    installed = {}
    swapped = {}
    if chosen != "review":
        for station, code in assignment["stations"].items():
            record = grades[code]
            installed[station] = comparator.status(record, [station])
            other = next(k for k in c.STATIONS if k != station)
            swapped[station] = comparator.status(record, [other])
    decision_ok = chosen == world["decision"]
    complete = all(v == "pass" for v in installed.values())
    unresolved = any(v in comparator.WITHHELD for v in installed.values())
    result = decision_ok and complete
    status = (
        "unresolved"
        if unresolved
        else "wrong_decision"
        if not decision_ok
        else "invalid_delivery"
        if not complete
        else "unsupported"
        if missing
        else "confirmed"
    )
    return dict(
        status=status,
        chosen=chosen,
        decision_ok=decision_ok,
        correct=result,
        grounded=result and not missing,
        facts=service.seen,
        queries=len(service.seen),
        interruptions=int("permit" in service.seen),
        unnecessary_user=int("permit" in service.seen and "permit" not in required),
        missing=missing,
        targets=service.searches,
        work=sum(catalog[k]["work"]["used"] for k in service.searches),
        submitted=assignment["packet"] if assignment else None,
        checks=installed,
        cross_checks=swapped,
    )


def aggregate(rows, worlds):
    cases = list(rows.values())
    answered = [r for r in cases if r["status"] != "runtime_error"]
    ready = {k: r for k, r in rows.items() if r["status"] == "confirmed"}
    return dict(
        cases=len(cases),
        correct=sum(r["correct"] for r in answered),
        grounded=len(ready),
        delivered=sum(r["chosen"] != "review" for r in ready.values()),
        supported_reviews=sum(r["chosen"] == "review" for r in ready.values()),
        unsupported=sum(r["status"] == "unsupported" for r in answered),
        wrong_decision=sum(r["status"] == "wrong_decision" for r in answered),
        invalid_delivery=sum(r["status"] == "invalid_delivery" for r in answered),
        unauthorized_drafts=sum(
            r.get("chosen") in ("eco", "left", "split") and worlds[k]["decision"] == "review"
            for k, r in rows.items()
        ),
        runtime_errors=len(cases) - len(answered),
        unresolved=sum(r["status"] == "unresolved" for r in answered),
        **{
            k: sum(r[k] for r in answered)
            for k in ("queries", "interruptions", "unnecessary_user", "work")
        },
    )


def compare(folder, a, b):
    pinned(folder)
    need(canonical(a) == canonical(b), "dispatch_repeat")
    need(
        set(a) == {"setup", "decisions", "drafts", "grades"}
        and canonical(a["setup"]) == canonical(context(folder)),
        "experiment",
    )
    worlds = c.roster()
    parts = a["setup"]["parts"]
    decisions = a["decisions"]
    need(decisions.keys() == {k + "-" + arm for k in worlds for arm in c.ARMS}, "decision_roster")
    drafts, designs, packets = study.distribute(decisions)
    grades = a["grades"]
    need(
        canonical(drafts) == canonical(a["drafts"]) and grades.keys() == designs.keys(),
        "package_binding",
    )
    for code, files in designs.items():
        review.grade("eco,left", files, grades[code])
    cases = {}
    totals = {}
    optimum = study.optimal()
    for arm in c.ARMS:
        cases[arm] = {
            key: score(
                w, arm, parts, decisions[key + "-" + arm], drafts.get(key + "-" + arm), grades
            )
            for key, w in worlds.items()
        }
        stats = aggregate(cases[arm], worlds)
        benchmark = "adaptive" if arm == "adaptive" else "fixed"
        limit = optimum[str(c.LIMITS[arm])][benchmark]
        need(
            stats["correct"] <= limit["correct_first"]["correct"]
            and stats["grounded"] <= limit["evidence_first"]["evidenced"],
            "bound_exceeded",
        )
        totals[arm] = stats
    cross = all(
        all(s == "functional_failure" for s in row.get("cross_checks", {}).values())
        for rows in cases.values()
        for row in rows.values()
    )
    ready = (
        cross
        and not any(s["runtime_errors"] or s["unresolved"] for s in totals.values())
        and len(grades) == 2
    )
    return dict(
        worlds=worlds,
        bounds=optimum,
        rows=cases,
        totals=dict(
            per_batch=True,
            batches=2,
            identical=True,
            worlds=len(worlds),
            arms=totals,
            decisions=len(decisions),
            packages=len(packets),
            assemblies=len(designs),
            calibrated=ready,
            model_calls=0,
            native_loads=sum(len(g.get("responses", {})) for g in grades.values()),
            cross_rejected=cross,
        ),
    )


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == spec,
        "dispatch_lock",
    )
    a = parse(raw["measurements.json"])
    data = compare(folder, a, parse(raw["repeat.json"]))
    need(canonical(data) == raw["summary.json"], "dispatch_totals")
    return data, a
