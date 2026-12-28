"""Offline consistency checks. Physical replay also reruns all searches and KiCad."""

import json
from math import dist
from pathlib import Path

from copperloop.placement.ablation import POLICIES, analyze
from copperloop.placement.dataset import LIMIT, Plan, TradeGoal
from copperloop.placement.joint import placement_order
from copperloop.placement.memory import identity
from copperloop.placement.repair import NEAR, branches
from copperloop.placement.search import BEAM, rotate_offset
from copperloop.placement.study import save
from copperloop.placement.study_verify import LEGAL, measurements, positive_number
from copperloop.placement.trade import TARGET, evaluate


def grade(view, row):
    plan = Plan.model_validate(row["plan"])
    if sorted(p.ref for p in plan.placements) != sorted(view["moving"]):
        raise ValueError("Invalid moving set")
    checks = row["checks"]
    raw = row["raw"]
    measurements(checks, raw)
    t = view["trade"]
    g = evaluate(dict(raw=raw), t["profile"], all(checks.values()), t["zero_full"])
    score = g["scores"][t["profile"]]
    if (
        row["score"] != score
        or row["passed"] is not (score >= TARGET)
        or not isinstance(row["faults"], list)
        or bool(row["faults"]) == g["feasible"]
    ):
        raise ValueError("Inconsistent score or failure")
    return identity(plan), (g["feasible"], score, all(checks[k] for k in LEGAL))


def check_trace(view, trace, history, grades, goal, policy):
    if policy is None:
        if trace is not None:
            raise ValueError("Original solver cannot use recovery")
        return

    def quality(i):
        faults = history[i]["faults"]
        return (*grades[i], -sum(f["kind"] == "blocked" for f in faults), -len(faults))

    n = len(history)
    best = max(range(n), key=quality) if policy.backtrack else n - 1
    feasible, score, _ = grades[best]
    near = feasible and TARGET - score <= NEAR
    kind = "refine" if near else "rebalance" if feasible else "reroute"
    risk = any(f["kind"] in ("blocked", "length") for r in history for f in r["faults"])
    issues = history[best]["faults"]
    nets = {f.get("net") for f in issues}
    focus = [item for f in issues for item in f.get("refs", [])]
    for link in view["links"]:
        if link["net"] in nets:
            focus.extend(p.split(".")[0] for p in (link["pin"], link["target"]))
    focus = list(dict.fromkeys(k for k in focus if k in view["moving"]))
    weights = view["trade"]["weights"]
    t = view["trade"]
    points = evaluate(dict(raw=history[best]["raw"]), t["profile"], feasible, t["zero_full"])[
        "points"
    ]
    losses = {k: round(w - points[k], 3) for k, w in weights.items()} if feasible else {}
    width = (32 if n == 1 else 20) if near else (28 if n == 1 else 16)
    widths = [width, BEAM - width] if policy.restart else [BEAM]
    expected = dict(
        anchor=best + 1,
        backtrack=best != n - 1,
        kind=kind,
        remaining=LIMIT - n,
        route_risk=risk,
        issues=issues,
        focus=focus,
        losses=losses,
        widths=widths,
    )
    if any(trace[k] != v for k, v in expected.items()):
        raise ValueError("Inconsistent anchor or budget")
    options = []
    for (name, request), width, b in zip(
        branches(view, goal, expected)[: len(widths)], widths, trace["branches"], strict=True
    ):
        if (
            b["branch"] != name
            or b["beam"] != width
            or b["goal"] != request.model_dump(mode="json")
            or len(b["options"]) > LIMIT
        ):
            raise ValueError("Invalid branch")
        for j, c in enumerate(b["options"], 1):
            if (
                not all(positive_number(c[k]) for k in ("excess", "proxy", "access"))
                or c["proxy"] > 100
            ):
                raise ValueError("Invalid proxy metrics")
            merit = c["proxy"] - (10 if risk else 3) * c["access"]
            if name == "local" and c["proxy"] >= TARGET:
                merit += 8
            if round(merit, 4) != c["merit"] or (not policy.access and c["access"] != 0):
                raise ValueError("Incorrect access penalty or ranking")
            options.append(((c["excess"], -c["merit"]), name, j, request))
    _, winner, position, selected = min(options, key=lambda x: x[0])
    if (
        winner != trace["chosen"]
        or position != trace["position"]
        or trace["order"] != placement_order(view, "search", selected)
    ):
        raise ValueError("Incorrect candidate selection")


def priority(view, first):
    """Rebuild the public rule's first-element order without the private board."""
    points = dict(view["fixed_pins"])
    for p in Plan.model_validate(first["plan"]).placements:
        for name, offset in view["moving"][p.ref]["offsets"].items():
            dx, dy = rotate_offset(*offset, p.angle)
            points[name] = (p.x + dx, p.y + dy)
    pairs = []
    for link in view["links"]:
        span = round(dist(points[link["pin"]], points[link["target"]]), 6)
        if span > link["max_span"]:
            pairs.append((link["max_span"] - span, link))
    nets = {f["net"] for f in first["faults"] if f["kind"] in ("length", "blocked")}
    links = [link for _, link in sorted(pairs, key=lambda x: x[0])]
    links.extend(link for link in view["links"] if link["net"] in nets)
    refs = (link[k].split(".")[0] for link in links for k in ("pin", "target"))
    return list(dict.fromkeys(n for n in refs if n in view["moving"]))


def check_case(case, doc, seeds):
    view = doc["observation"]
    rows = case["measurements"]
    identities, grades = zip(*(grade(view, row) for row in rows), strict=True)
    if len(set(identities)) != len(rows):
        raise ValueError("Duplicated physical measurement")
    used = set()

    def lookup(i):
        if type(i) is not int or not 0 <= i < len(rows):
            raise ValueError("Invalid measurement reference")
        used.add(i)
        return rows[i]

    for state, seed in zip(case["states"], seeds, strict=True):
        start = state["start"]
        first = lookup(start)
        if (
            any(first[k] != seed[k] for k in ("plan", "checks", "raw", "score"))
            or any(state[k] != seed[k] for k in ("source", "origin"))
            or set(state["arms"]) != set(POLICIES)
        ):
            raise ValueError("Wrong starting state or incomplete arms")
        goals = [TradeGoal.model_validate(g) for g in state["requests"]]
        for g in goals:
            g.check(view["moving"])
        compact = view["trade"]["profile"] == "compact"
        c, s = (1, 0) if compact else (0, 1)
        weight = 3 if all(first["checks"].values()) else 1
        if len(goals) != 2 or goals != [
            TradeGoal(
                scope="global",
                objective="shortest",
                compact=c * weight,
                separate=s * weight,
                first=priority(view, first),
            ),
            TradeGoal(
                scope="global",
                objective="minimax",
                compact=5 * c,
                separate=5 * s,
                spread=2,
                first=list(view["moving"])[::-1],
            ),
        ]:
            raise ValueError("Unexpected retry requests")
        for name, policy in POLICIES.items():
            arm = state["arms"][name]
            indices = [start]
            if len(arm["attempts"]) > LIMIT - 1:
                raise ValueError("Exceeded retry limit")
            for k, step in enumerate(arm["attempts"]):
                i = step["index"]
                lookup(i)
                if rows[indices[-1]]["passed"] or i in indices:
                    raise ValueError("Repeated layout or submission after pass")
                check_trace(
                    view,
                    step["repair"],
                    [rows[j] for j in indices],
                    [grades[j] for j in indices],
                    goals[k],
                    policy,
                )
                indices.append(i)
            best = max(indices, key=grades.__getitem__)
            reason = (
                "pass"
                if rows[best]["passed"]
                else "budget"
                if len(indices) == LIMIT
                else "exhausted"
            )
            if (
                arm["selected"] != best
                or arm["passed"] is not rows[best]["passed"]
                or arm["score"] != rows[best]["score"]
                or arm["stop"] != reason
            ):
                raise ValueError("Inconsistent retained result")
    if len(used) != len(rows):
        raise ValueError("Unreferenced measurement")


def validate(data, plan, jobs):
    try:
        if data["protocol"] != plan or set(data["cases"]) != set(jobs):
            raise ValueError("Unknown protocol or case set")
        for key, (doc, seeds) in jobs.items():
            check_case(data["cases"][key], doc, seeds)
    except (KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
        raise ValueError("Malformed study evidence") from exc


def report(root, data, plan, jobs):
    validate(data, plan, jobs)
    stats = analyze(data)
    save(root / "statistics.json", stats)
    print(stats["counts"], flush=True)
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    models = json.loads(Path(__file__).with_name("models.json").read_bytes())
    diagnostic = json.loads(Path(__file__).with_name("interaction.json").read_bytes())
    payload = json.dumps(
        dict(
            **data,
            statistics=stats,
            models=models,
            diagnostic=diagnostic,
            views={k: j[0]["observation"] for k, j in jobs.items()},
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    path = root / "index.html"
    path.write_text(template.replace("__DATA__", payload.replace("<", "\\u003c")), encoding="utf-8")
    print(f"Report: {path.resolve().as_uri()}")
