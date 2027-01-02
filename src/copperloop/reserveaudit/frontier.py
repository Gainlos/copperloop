"""Audit forecast errors, then verify every stock-dependent switch of design."""

from collections import Counter, defaultdict
from itertools import product

from ..reserveplan import runner as r
from ..transferlab.contract import need

e, p = r.e, r.p


def audit(folder):
    base = folder.parent
    previous, _, prices = r.load(base / "v112")
    grades = e.inv.lookup(r.prior.window.load(base / "v104")[1])
    profiles = r.prior.search.load(base / "v109")[1]["directed"]
    spec = e.catalog.FILL
    model = p.client.model_of(spec)
    rows = {}
    errors = []
    confirmed = defaultdict(list)
    ordered = p.choices(spec, 0, "joint", prices)
    need(len(ordered) == len(set(ordered)) == len(grades) == 6144, "universe")
    for i, q in enumerate(e.catalog.CHOICES):
        top, d = q
        marks = grades[q]
        legal, _ = p.client.original.estimate(spec, top, d)
        mv = p.prediction(model, top, d, "joint")
        actual = min(marks[:7])
        valid = min(marks) >= 0
        steps, pass_probe, _ = profiles[i]
        need(valid == (legal and mv >= 0) == pass_probe, "eligibility")
        if valid:
            need(actual == mv and steps == 9, "accuracy")
            mm, vias = prices[top]
            rows[i] = dict(top=list(top), parts=list(d), mm=mm, vias=vias, mv=mv)
            confirmed[d].append(((mm, vias, -actual, e.inv.edits(top), top, d), i))
        elif actual != mv:
            need(actual < mv < 0, "negative")
            errors.append(dict(index=i, predicted=mv, actual=actual))
    # Distribute ordered candidates into the blocks they can supply.
    switches = [[] for _ in range(e.inv.SIZE)]
    ranks = [e.catalog.BY_CHOICE[q] for q in ordered]
    need(set(ranks[: len(rows)]) == set(rows), "prefix")
    for i in ranks[: len(rows)]:
        mv = rows[i]["mv"]
        for index in e.compute.blocks()[e.catalog.CHOICES[i][1]]:
            chain = switches[index]
            if not chain or rows[chain[-1]]["mv"] < mv:
                chain.append(i)
    return rows, switches, confirmed, errors, previous


def independent(switches, confirmed):
    # Rebuild each order directly from its three decoded lists, without stock blocks.
    for index, chain in enumerate(switches):
        stock = e.inv.decode(index)
        offers = sorted(x for d in product(*stock) for x in confirmed.get(d, ()))
        best = -1
        expected = []
        for key, k in offers:
            if -key[2] > best:
                best = -key[2]
                expected.append(k)
        need(expected == chain, "order")


def summarize(rows, switches, errors, previous):
    choices = Counter(map(len, switches))
    total = len(switches) - choices[0]
    stats = previous["results"]["joint"]["targets"]
    for level in p.TARGETS:
        hit = 0
        length = 0
        for chain in switches:
            if not chain:
                continue
            chosen = next((k for k in chain if rows[k]["mv"] >= level), None)
            hit += chosen is not None
            length += round(rows[chain[0] if chosen is None else chosen]["mm"] * 1e6)
        ref = stats[str(level)]
        need(
            hit == ref["eligible"] and round(length / total / 1e6, 6) == ref["mean_mm"], "aggregate"
        )
    return dict(
        previous=r.LOCK,
        counts={str(k): v for k, v in choices.items()},
        orders=e.inv.SIZE,
        valid=len(rows),
        levels=len({row["mv"] for row in rows.values()}),
        chosen=len({k for chain in switches for k in chain}),
        maximum=max(choices),
        first_longest=next(i for i, chain in enumerate(switches) if len(chain) == max(choices)),
        switches=sum(len(chain) for chain in switches) - total,
        errors=errors,
        digest=r.pin(switches),
        designs=r.pin({str(k): v for k, v in rows.items()}),
    )


def calculate(folder, repeat=False):
    rows, switches, confirmed, errors, previous = audit(folder)
    if repeat:
        independent(switches, confirmed)
    return summarize(rows, switches, errors, previous), rows, switches
