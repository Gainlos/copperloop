"""Deterministic participant logic. Runs with a callable tool transport and no host APIs."""

from itertools import product

import numpy as np


def retune(draft, samples):
    """Use midpoint cuts between the observed bands, with one shared decoder."""
    bands = np.array([row["reading"]["bands"] for row in samples.values()])
    left = bands[:, :-1, 1].max(axis=0)
    right = bands[:, 1:, 0].min(axis=0)
    cuts = np.round((left + right) / 2, 10).tolist()
    return (
        dict(draft, thresholds=cuts)
        if all(a < b for a, b in zip([0, *cuts], [*cuts, 1], strict=True))
        else None
    )


def local(spec, draft, planner):
    """Try to keep the exact circuit. Prefer the fewest and smallest site changes."""
    design = draft["design"]
    shape, a, b, x, cap = design
    _, _, z, swing = planner._port(
        spec, shape, np.array([[a, b, x]], float), planner._endpoints(spec, False)
    )
    good = {}
    for tag, choices in spec["sites"].items():
        loads = np.array([v for _, v in choices], float)
        margin = planner._dynamic(spec, loads, cap, z[0], swing[0])
        good[tag] = [n for (n, _), d in zip(choices, margin, strict=True) if min(d) >= 0]
    tags = sorted(good)
    places = list(product(*(good[k] for k in tags)))
    if not places:
        return None
    old = tuple(draft["positions"][k] for k in tags)

    def rank(opt):
        changes = [abs(p - q) for p, q in zip(opt, old, strict=True)]
        return sum(x != 0 for x in changes), sum(changes), sum(opt), opt

    winner = min(places, key=rank)
    return dict(draft, positions=dict(zip(tags, winner, strict=True)))


def solve(ask, mode, planner):
    first = ask("monitor_brief", {})
    head = first["head"]
    spec = first["spec"]
    draft = first["draft"]
    index = 0

    def send(tool, **args):
        nonlocal head, index
        index += 1
        out = ask("monitor_" + tool, dict(head=head, request_id="r" + str(index), **args))
        if out.get("ok") is not True:
            raise ValueError("rejected")
        head = out["head"]
        return out

    scope = "nominal" if mode == "nominal" else "endpoints"

    def check():
        return {
            tag: send("measure", assembly=tag, scope=scope)["test"]
            for tag in sorted(draft["positions"])
        }

    tests = check()
    errors = sorted({cause for t in tests.values() for cause in t["reading"]["failures"]})
    decision = "retain"
    work = 0
    action = "submit"
    if mode == "rebuild" or (errors and mode != "keep"):
        new = None
        if mode != "rebuild" and errors == ["thresholds"]:
            decision = "decoder"
            new = retune(draft, tests)
        if mode != "rebuild" and errors and set(errors) <= {"settle", "glitch"}:
            decision = "position"
            work = 256 + sum(len(v) for v in spec["sites"].values())
            new = local(spec, draft, planner)
        if not new or new == draft:
            decision = "search"
            plan = planner.plan(dict(spec, budget=spec["budget"] - work))
            work += plan["work"]["used"]
            if plan["status"] == "proposed":
                new = {k: plan[k] for k in draft}
            else:
                decision = plan["status"]
                action = "refer"
        if action == "submit" and new != draft:
            shape, a, b, x, c = new["design"]
            send(
                "revise",
                shape=shape,
                resistors_k=[a, b, x],
                capacitor_pf=c,
                positions=new["positions"],
                thresholds=new["thresholds"],
            )
            check()
    receipt = send("finish", action=action)["final"]
    return dict(decision=decision, trigger=errors, work=work, final=receipt)
