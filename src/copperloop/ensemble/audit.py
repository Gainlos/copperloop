"""Reconstruct every trial from the routed bytes and check impossible demands separately."""

from collections import Counter

from ..blind.workorder import canonical
from ..chord import assembly, decoder, matrix
from ..chord import audit as electrical
from ..chord.study import pin
from ..engineering.review import fingerprint
from ..transferlab.contract import need
from . import estimate, proof, solver
from . import orders as o


def route(key, entry):
    slots, diodes, paths = entry["slots"], entry["diodes"], entry["wires"]
    need(key == pin([slots, diodes]), "route_identity")
    assembly.validate(paths, assembly.plan(slots, diodes)[-1])
    length = sum(abs(x - a) + abs(y - b) for _, _, x, y, a, b in paths["tracks"])
    vias = len(paths["vias"])
    lower = estimate.lower(slots, diodes)
    expected = dict(
        slots=slots,
        diodes=diodes,
        lower=lower,
        length=length,
        vias=vias,
        cost=length + o.VIA * vias,
    )
    need(
        lower <= length and canonical({**expected, "wires": paths}) == canonical(entry),
        "route_cost",
    )
    return dict(**expected, route=pin(paths))


def logical(slots, parts, actions):
    seen = {}
    for keys in actions:
        bits = matrix.signature(slots, parts, keys)
        if bits in seen:
            return dict(first=list(seen[bits]), second=list(keys), bits=bits)
        seen[bits] = keys
    return None


def project(attempt, setup):
    return setup["routes"][pin([attempt["slots"], attempt["diodes"]])]


def recover(name, trial, setup):
    selected = trial["attempts"][trial["winner"]]
    chosen = project(selected, setup)
    slots, parts = chosen["slots"], chosen["diodes"]
    panel = assembly.emit(slots, parts, chosen["wires"])
    actions = o.actions(o.pairs(name))
    table = decoder.synthesize(slots, parts, actions)
    delivery = {**panel, decoder.FILE: decoder.emit(table)}
    need(
        trial["board"] == fingerprint(panel)
        and trial["decoder"] == pin(table)
        and trial["submission"] == fingerprint(delivery),
        "submission_identity",
    )
    return panel, delivery


def measure(name, trial, setup, record, verified):
    groups = o.pairs(name)
    actions = o.actions(groups)
    panel, delivery = recover(name, trial, setup)
    board = trial["board"]
    if board not in verified:
        verified[board] = electrical.panel(board, panel, record)
    design = verified[board]
    selected = trial["attempts"][trial["winner"]]
    cost = design["cost"]
    slots, parts = design["slots"], design["diodes"]
    need(
        selected["length"] * assembly.STEP == cost["length_um"]
        and selected["vias"] == cost["vias"]
        and selected["slots"] == slots
        and selected["diodes"] == parts,
        "saved_cost",
    )
    issue = logical(slots, parts, actions)
    separate = [logical(slots, parts, o.actions([p])) is None for p in groups]
    table = decoder.read(delivery[decoder.FILE])
    measured = electrical.score(record, actions, table)
    good = issue is None and measured["status"] == "pass"
    return dict(
        status="delivered" if good else "failed",
        separate=separate,
        ideal=issue,
        measured=measured,
        panel=board,
        submission=trial["submission"],
        quality=selected["cost"],
        cost=cost,
    )


def contest(name, instance, setup, records, verified, routes, proofs):
    groups = o.pairs(name)
    actions = o.actions(groups)
    exact = solver.solve(groups)
    need(
        canonical(exact) == canonical(instance["exact"]) and exact["actions"] == len(actions),
        "logical_count",
    )
    minimum = exact["minimum"]
    bound = None
    certificate = None
    if minimum is None:
        need(setup["proofs"][name] == pin(proofs[name]), "proof_identity")
        certificate = proof.check(groups, proofs[name])
        need(certificate["labeled"] + certificate["reverse_labeled"] == 59149440, "coverage")
    else:
        # Bound across all assignments with minimum diode count. Obstacles can only raise cost.
        optimal = estimate.rank_orbits(solver.iter_feasible(groups, minimum), 1)[0]
        bound = estimate.lower(*optimal)
    outcomes = {}
    for arm in o.ARMS:
        trial = instance["trials"][arm]
        attempts = trial["attempts"]
        limit = o.SEARCH if arm in ("shortlist", "diverse") else 1
        need(type(attempts) is list and len(attempts) <= limit, "route_limit")
        record = dict(routes=len(attempts), attempted_costs=[r["cost"] for r in attempts])
        if not attempts:
            state = trial["state"]
            need(
                trial["winner"] is None
                and "submission" not in trial
                and (
                    state == "needs_redesign"
                    and arm in ("separate", "keep")
                    or state == "no_solution"
                    and certificate
                    and arm not in ("separate", "keep")
                ),
                "invalid_refusal",
            )
            outcomes[arm] = dict(record, status=state)
            continue
        need(trial["state"] == "route" and type(trial["winner"]) is int, "decision")
        for candidate in attempts:
            key = pin([candidate["slots"], candidate["diodes"]])
            need(canonical(routes[key]) == canonical(candidate), "charge")
            if arm not in ("separate", "keep"):
                need(
                    sum(candidate["diodes"]) == minimum and candidate["cost"] >= bound,
                    "lower_bound",
                )
        winner = min(
            range(len(attempts)),
            key=lambda i: tuple(
                attempts[i][k] for k in ("cost", "vias", "length", "slots", "diodes")
            ),
        )
        need(winner == trial["winner"], "candidate_selection")
        accepted = measure(name, trial, setup, records[trial["board"]], verified)
        outcomes[arm] = dict(
            record,
            **accepted,
            lower_gap=accepted["quality"] - bound
            if bound is not None
            and accepted["status"] == "delivered"
            and accepted["cost"]["diodes"] == minimum
            else None,
        )
    return dict(
        groups=list(map(list, groups)),
        actions=len(actions),
        exact=exact,
        certificate=certificate,
        bound=bound,
        outcomes=outcomes,
    )


def grade(setup, proofs, data):
    need(
        data["setup"] == pin(setup)
        and set(setup["orders"]) == set(o.GROUPS)
        and set(proofs) == set(setup["proofs"]) == {"M7", "M8"},
        "cohort",
    )
    verified = {}
    routes = {k: route(k, v) for k, v in setup["routes"].items()}
    results = {
        name: contest(name, setup["orders"][name], setup, data["records"], verified, routes, proofs)
        for name in o.GROUPS
    }
    need(verified.keys() == data["records"].keys(), "native_coverage")
    totals = {}
    for arm in o.ARMS:
        subset = [v["outcomes"][arm] for v in results.values()]
        delivered = [v for v in subset if v["status"] == "delivered"]
        totals[arm] = dict(
            status=dict(Counter(v["status"] for v in subset)),
            routes=sum(v["routes"] for v in subset),
            passed=len(delivered),
            proved=sum(v["status"] == "no_solution" for v in subset),
            costs={k: sum(v["cost"][k] for v in delivered) for k in ("length_um", "vias", "diodes")}
            if delivered
            else None,
            quality=sum(v["quality"] for v in delivered) if delivered else None,
        )
    comparison = {}
    for a, b in (("lower", "first"), ("shortlist", "lower"), ("diverse", "shortlist")):
        pairs = []
        for value in results.values():
            x, y = (value["outcomes"][k] for k in (a, b))
            if x["status"] == y["status"] == "delivered":
                pairs.append(x["quality"] - y["quality"])
        comparison[a + "-vs-" + b] = dict(
            paired=len(pairs),
            wins=sum(k < 0 for k in pairs),
            ties=pairs.count(0),
            losses=sum(k > 0 for k in pairs),
            difference=sum(pairs),
        )
    numbers = dict(
        arms=totals,
        comparisons=comparison,
        distinct_routes=len(routes),
        native_panels=len(verified),
        products=1,
        models=0,
    )
    return dict(totals=numbers, records=results)
