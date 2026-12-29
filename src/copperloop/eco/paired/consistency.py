"""Repeat the anonymous ECO choice with both presentations and separate conversations."""

import asyncio
import json
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations, product

from ...benchmark.runner import workspace
from ...models import live_model
from ..report import render
from ..runner import write
from . import referee as f
from .report import require
from .runner import replay_case

PROTOCOL = "eco-consistency-0.7.19"
FIRST = "7f7302df6fd4edcd547d6629feb3d9b9313efbfe40948bb688c912eeef775a79"


def schedule(cards):
    slots = list(f.schedule(cards))
    # Reverse the first schedule, then rotate by one card within each half.
    for r, indices in enumerate(
        (
            list(reversed(range(len(slots)))),
            [h + (i + 1) % len(cards) for h in (0, len(cards)) for i in range(len(cards))],
        ),
        2,
    ):
        for i in indices:
            yield r, i, slots[i][2]


def design(first, cards):
    return dict(
        initial=f.digest(first),
        model=first["model"],
        panel=f.PANEL_HASH,
        methods=list(f.METHODS),
        repeats=3,
        additional=[dict(round=r, slot=i, sha256=f.digest(t)) for r, i, t in schedule(cards)],
    )


async def collect(model, cards, root):
    answers = []
    for n, (r, i, t) in enumerate(schedule(cards), 1):
        item = dict(round=r, slot=i, answer=await f.request(model, t))
        write(root / f"answer-{n:02}.json", item)
        answers.append(item)
        print("Round", r, "answered", n, flush=True)
    return answers


def assemble(data, first, cards):
    require(
        data["protocol"] == PROTOCOL and data["design"] == design(first, cards),
        "changed repeat plan",
    )
    n = 2 * len(cards)
    require(len(data["answers"]) == n * 2, "expected two complete new rounds")
    rounds = [first["answers"], [None] * n, [None] * n]
    for record, (r, i, t) in zip(data["answers"], schedule(cards), strict=True):
        require((record["round"], record["slot"]) == (r, i), "changed presentation order")
        answer = f.Answer.model_validate(record["answer"])
        require(answer.prompt_sha256 == f.digest(t), "changed prompt")
        rounds[r - 1][i] = answer.model_dump()
    return rounds


def discordance(native, swapped):
    require(len(native) == len(swapped) == 3, "expected triples")
    within = sum(a != b for seq in (native, swapped) for a, b in combinations(seq, 2))
    between = sum(a != b for a, b in product(native, swapped))
    paired = sum(a != b for a, b in zip(native, swapped, strict=True))
    return dict(
        within=within,
        between=between,
        paired=paired,
        always_opposed=between == 9,
        unstable=within > 0,
    )


def audit(data, first, cards, refs, stats):
    rounds = assemble(data, first, cards)
    results = [f.analyse(dict(answers=answers), cards, refs, stats) for answers in rounds]
    rows = []
    for code in cards:
        subset = [[g for g in result["rows"] if g["card"] == code] for result in results]
        group = subset[0]
        orders = {m: [s[0]["selected"][m] for s in subset] for m in ("native", "swapped")}
        rows.append(
            dict(
                card=code,
                case=group[0]["case"],
                starts=[g["index"] for g in group],
                **orders,
                **discordance(orders["native"], orders["swapped"]),
                passes={a: sum(g["passed"][a] for g in group) for a in f.ARMS},
            )
        )
    n = len(cards)
    totals = {
        k: sum(row[k] for row in rows)
        for k in ("within", "between", "paired", "always_opposed", "unstable")
    }
    counts = dict(within=6 * n, between=9 * n, paired=3 * n)
    return dict(
        rows=rows,
        totals=totals,
        comparisons=counts,
        scores=[r["totals"] for r in results],
        usage=[r["usage"] for r in results],
        labels=[sum(a["choice"]["choice"] == "Y" for a in seq) for seq in rounds],
    )


def main(args, prior):
    root = workspace(args.out)
    first = json.loads(args.baseline.read_bytes())
    require(f.digest(first) == FIRST, "expected v0.7.18 first round")
    panel, cards, refs, stats = f.load_panel(args.panel)
    f.audit(first, panel, cards, refs, stats)
    data = prior
    if not data:
        data = dict(protocol=PROTOCOL, design=design(first, cards))
        write(root / "design.json", data)
        if not args.live:
            print("Repeat plan prepared. Pass --live to run", 4 * len(cards), "new requests.")
            return 0
        model = live_model(first["model"], dsh=args.dsh)
        data["answers"] = asyncio.run(collect(model, cards, root))
    summary = audit(data, first, cards, refs, stats)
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
                for k, c in panel["cases"].items()
            ]
            for job in jobs:
                job.result()
    write(root / "summary.json", data)
    render(root, dict(**data, stats=summary, baseline=first), summary, "consistency.html")
    return 0
