"""Check recorded proposals, measurements, feedback, budgets and transfer contrasts."""

import re
from collections import Counter
from itertools import permutations
from math import dist, isfinite

from ..report import render
from .orders import GRID, LIMIT, PAIRS, PROTOCOL, Proposal, Sites
from .planner import feedback, won
from .runner import CONTROLS, SOURCE, conditions, design, example, schedule
from .verifier import chain


def require(value, reason):
    if not value:
        raise ValueError(f"Invalid paired ECO evidence: {reason}")


def audit_view(view, order):
    require(view["order"] == order.public(), "work order")

    def coords(values, size):
        return (
            isinstance(values, list)
            and len(values) == size
            and all(type(v) in (int, float) and isfinite(v) for v in values)
        )

    bodies = view["bodies"]
    require(len(bodies) == 2 and all(coords(b, 4) for b in bodies), "courtyards")
    for body, (_, x, y, _) in zip(bodies, order.start, strict=True):
        require(body[0] < x < body[2] and body[1] < y < body[3], "center")
    lengths = view["fixed_length_mm"]
    require(coords(lengths, 4) and min(lengths) >= 0, "locked lengths")
    for i, (name, pins) in enumerate(zip(order.nets, view["pins"], strict=True)):
        ref = order.start[i // 2][0]
        require(
            len(pins) == 2
            and all(coords(pt, 2) for pt in pins.values())
            and sum(n.startswith(ref + ".") for n in pins) == 1,
            "pins",
        )
        launch = next((x for x in order.launches if x.signal == name), None)
        require((lengths[i] > 0) == bool(launch), "locked run")
        if launch:
            require(pins[launch.pin] == list(launch.anchor), "launch point")


def audit_trial(t, view, order):
    p = Proposal.model_validate(t["proposal"])
    g = t["grade"]
    issue = t["failure"]
    if issue is not None:
        require(g is None, "failed builds must have no grade")
        if issue["stage"] == "placement":
            require(
                isinstance(issue["problems"], dict) and issue["problems"], "empty placement issue"
            )
        else:
            idx = p.order.index(issue["failed_net"])
            require(
                issue["stage"] == "routing"
                and set(issue["blocking_indices"]) <= set(p.order[:idx]),
                "routing blockers",
            )
        return
    require(any(p.a) and any(p.b), "unmoved part")
    require(g["positions"] == order.plan(p).model_dump(mode="json"), "placement")
    routes = g["routes"]
    require([r["net"] for r in routes] == list(order.nets), "net identities")
    for i, r in enumerate(routes):
        ref = order.start[i // 2][0]
        delta = (p.a, p.b)[i // 2]
        endpoints = [
            tuple(round(v + d * GRID, 6) for v, d in zip(point, delta, strict=True))
            if n.startswith(ref + ".")
            else point
            for n, point in view["pins"][i].items()
        ]
        edges = r["segments"]
        require(r["chain"] == chain(edges, endpoints), "chain")
        mm = sum(dist(a, b) for a, b in edges) + view["fixed_length_mm"][i]
        require(
            abs(r["length_mm"] - mm) < 1.2e-6
            and 0 <= r["retained_mm"] <= min(r["original_mm"], r["length_mm"]) + 1e-6,
            "length",
        )
    lengths = [round(sum(r["length_mm"] for r in routes[j : j + 2]), 6) for j in (0, 2)]
    skew = round(abs(lengths[0] - lengths[1]), 6)
    require(lengths == g["lengths_mm"] and skew == g["skew_mm"], "channel measurements")
    require(
        all(type(g[k]) is int and g[k] >= 0 for k in ("errors", "opens", "dangling")), "DRC counts"
    )
    checks = g["checks"]
    outside = g["outside_mm2"]
    expected = dict(
        drc=g["errors"] == 0,
        connected=g["opens"] == 0,
        no_dangling=g["dangling"] == 0,
        preserved=True,
        movement=True,
        placement=checks["placement"],
        geometry=all(r["spec"] and r["clear"] for r in routes),
        topology=all(r["connected"] and r["chain"] for r in routes),
        length=max(lengths) <= order.length,
        skew=skew <= order.skew,
        locality=outside is not None and 0 <= outside <= order.outside,
    )
    require(checks == expected and all(type(v) is bool for v in checks.values()), "grade checks")
    reuse = sum(r["retained_mm"] for r in routes) / sum(r["original_mm"] for r in routes)
    score = (
        round(80 + 10 * min(1, reuse) + 10 * (1 - skew / order.skew), 3)
        if all(checks.values())
        else 0
    )
    require(g["passed"] is all(checks.values()) and score == g["score"], "grade or score")


def validate_row(r, view, order):
    attempts = r["attempts"]
    probes = r["probes"]
    error = r["error"]
    require(error is None or (isinstance(error, str) and error.isidentifier()), "session status")
    require((attempts or error) and len(attempts) <= LIMIT and len(probes) <= 1, "tool budget")
    seen = set()
    for i, t in enumerate(attempts):
        audit_trial(t, view, order)
        code = Proposal.model_validate(t["proposal"]).model_dump_json()
        require(
            code not in seen and (not won(t) or i + 1 == len(attempts)),
            "duplicate or post-pass trial",
        )
        seen.add(code)
    require(r["replies"] == [feedback(t, LIMIT - i) for i, t in enumerate(attempts, 1)], "feedback")
    for probe in probes:
        outcomes = probe["reply"]["placement_problems"]
        require(1 <= len(probe["sites"]) <= 6 and len(outcomes) == len(probe["sites"]), "probe")
        for item in probe["sites"]:
            Sites.model_validate(item)
    u = r["usage"]
    require(
        all(
            type(u[k]) is int and u[k] >= 0
            for k in ("requests", "input_tokens", "output_tokens", "tool_calls")
        )
        and isfinite(u["elapsed_seconds"])
        and u["elapsed_seconds"] >= 0,
        "usage",
    )
    require(u["requests"] <= 7 and u["tool_calls"] <= 6, "tool budget")
    if not error or attempts or probes:
        require(u["tool_calls"] == 1 + len(probes) + len(attempts), "tool count")


def first(r):
    return bool(r["attempts"] and won(r["attempts"][0]))


def passed(r):
    return any(map(won, r["attempts"]))


def summarize(rows):
    trials = [t for r in rows for t in r["attempts"]]
    failures = Counter()
    for t in trials:
        if t["failure"]:
            failures[t["failure"]["stage"]] += 1
        else:
            failures.update(k for k, v in t["grade"]["checks"].items() if not v)
    return dict(
        n=len(rows),
        first=sum(map(first, rows)),
        passed=sum(map(passed, rows)),
        recovered=sum(passed(r) and not first(r) for r in rows),
        attempts=len(trials),
        graded=sum(t["grade"] is not None for t in trials),
        errors=sum(bool(r["error"]) for r in rows),
        probed=sum(bool(r["probes"]) for r in rows),
        tokens=sum(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows),
        failures=dict(failures),
    )


def validate(data):
    plan = data["design"]
    keys = plan["cases"]
    n = plan["repeats"]
    require(
        data["protocol"] == PROTOCOL
        and keys
        and set(keys) == set(data["cases"]) == set(data["controls"])
        and len(keys) == len(set(keys))
        and type(n) is int
        and n in (0, 2, 3, 4, 5, 6, 7, 8)
        and plan == design(keys, n),
        "design",
    )
    require(
        (n and re.fullmatch(r"deepseek:[\w.\-]+", data["model"]))
        or (not n and data["model"] is None),
        "model",
    )
    result = {}
    for k in keys:
        order = PAIRS[k]
        view = data["cases"][k]
        audit_view(view, order)
        c = data["controls"][k]
        for t, seq in zip(c["sweep"], permutations(range(1, 5)), strict=True):
            a, b = CONTROLS[k]
            require(t["proposal"] == dict(a=a, b=b, order=list(seq)), "control permutation")
            audit_trial(t, view, order)
        require(won(c["sweep"][0]), "no passing calibration")
        if k != SOURCE:
            require(c["copy"]["proposal"] == example(), "changed source example")
            audit_trial(c["copy"], view, order)
        else:
            require(c["copy"] is None, "source leakage")
        result[k] = dict(
            passing_orders=sum(map(won, c["sweep"])),
            routable=sum(t["grade"] is not None for t in c["sweep"]),
            copy_passed=won(c["copy"]) if c["copy"] else None,
        )
    for slot, r in zip(schedule(keys, n), data["rows"], strict=True):
        k = slot[0]
        require(slot == (r["case"], r["repeat"], r["arm"]), "session schedule")
        validate_row(r, data["cases"][k], PAIRS[k])
    for k in keys:
        result[k]["arms"] = {
            a: summarize([r for r in data["rows"] if r["case"] == k and r["arm"] == a])
            for a in conditions(k)
        }
    targets = [r for r in data["rows"] if r["case"] != SOURCE]
    return dict(
        boards=result,
        targets={a: summarize([r for r in targets if r["arm"] == a]) for a in ("cold", "transfer")},
    )


def audit(data):
    try:
        return validate(data)
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed paired ECO evidence") from exc


def report(root, data, stats):
    render(root, dict(data, stats=stats), stats, "paired.html")
