"""Cross the displayed order with the choice labels while keeping recovery options fixed."""

import asyncio
import json
from collections import Counter

from ...benchmark.runner import workspace
from ...models import live_model
from ..report import render
from ..runner import write
from . import referee as f
from .consistency import FIRST
from .report import require

PROTOCOL = "eco-factorial-0.7.20"


def reversed_keys(text):
    """Swap the physical key positions only. Sorting the outer object would undo the test."""
    fields = json.loads(text)
    require(list(fields)[:2] == ["X", "Y"], "expected X and Y first")
    y, x = fields.pop("Y"), fields.pop("X")
    return json.dumps(dict(Y=y, X=x, **fields), separators=(",", ":"), allow_nan=False)


def schedule(cards):
    for code, swap, text in f.schedule(cards):
        yield code, swap, reversed_keys(text)


def design(first, cards):
    return dict(
        initial=f.digest(first),
        model=first["model"],
        panel=f.PANEL_HASH,
        additional=[
            dict(card=code, swap=swap, sha256=f.digest(t)) for code, swap, t in schedule(cards)
        ],
    )


async def collect(model, cards, root):
    answers = []
    for n, (_, _, text) in enumerate(schedule(cards), 1):
        item = await f.request(model, text)
        write(root / f"answer-{n:02}.json", item)
        answers.append(item)
        print("Answered", n, flush=True)
    return answers


def classify(labels):
    """Cells are XY with X=C then X=T, followed by YX with X=C then X=T."""
    require(len(labels) == 4 and set(labels) <= {"X", "Y"}, "four option labels")
    positions = [int(y == "Y") ^ (i // 2) for i, y in enumerate(labels)]
    moves = [f.ARMS[int(y == "Y") ^ (i % 2)] for i, y in enumerate(labels)]
    if len(set(moves)) == 1:
        kind = "strategy"
    elif len(set(labels)) == 1:
        kind = "label"
    elif len(set(positions)) == 1:
        kind = "position"
    else:
        kind = "mixed"
    return dict(
        kind=kind,
        answers=labels,
        moves=moves,
        relabel=sum(moves[i] != moves[3 - i] for i in (0, 1)),
        reorder=sum(moves[i] != moves[i + 2] for i in (0, 1)),
    )


def audit(data, first, cards, refs, stats):
    require(
        data["protocol"] == PROTOCOL and data["design"] == design(first, cards),
        "changed factorial plan",
    )
    require(len(data["answers"]) == 2 * len(cards), "incomplete reversed questions")
    labels = {code: [None] * 4 for code in cards}
    usage = dict(input_tokens=0, output_tokens=0)
    for rev, (plan, answers) in enumerate(
        ((f.schedule(cards), first["answers"]), (schedule(cards), data["answers"]))
    ):
        for (code, swap, text), record in zip(plan, answers, strict=True):
            answer = f.Answer.model_validate(record)
            require(answer.prompt_sha256 == f.digest(text), "changed option order")
            for k in usage:
                usage[k] += record[k]
            labels[code][2 * rev + swap] = answer.choice.choice
    choices = {k: classify(v) for k, v in labels.items()}
    rows = []
    for k, result in choices.items():
        group = [g for r, g in zip(refs, stats["groups"], strict=True) if r["card"] == k]
        rows.append(
            dict(card=k, case=group[0]["case"], starts=[g["index"] for g in group], **result)
        )
    totals = dict(Counter(r["kind"] for r in rows))
    scores = []
    for i in range(4):
        selected = [
            g[choices[r["card"]]["moves"][i] if r["card"] else f.ARMS[0]]
            for r, g in zip(refs, stats["groups"], strict=True)
        ]
        scores.append(
            dict(
                passed=sum(v["passed"] for v in selected),
                attempts=sum(v["attempts"] for v in selected),
            )
        )
    return dict(
        rows=rows,
        kinds=totals,
        scores=scores,
        usage=usage,
        **{m: sum(r[m] for r in rows) for m in ("relabel", "reorder")},
    )


def main(args, prior):
    root = workspace(args.out)
    first = json.loads(args.baseline.read_bytes())
    require(f.digest(first) == FIRST, "expected v0.7.18 first round")
    panel, cards, refs, stats = f.load_panel(args.panel, jobs=args.audit_jobs)
    f.audit(first, panel, cards, refs, stats)
    data = prior
    if not data:
        data = dict(protocol=PROTOCOL, design=design(first, cards))
        write(root / "design.json", data)
        if not args.live:
            write(root / "prompts.json", [t for _, _, t in schedule(cards)])
            print(
                "Reversed key order prepared. Pass --live to run", 2 * len(cards), "new requests."
            )
            return 0
        model = live_model(first["model"], dsh=args.dsh)
        data["answers"] = asyncio.run(collect(model, cards, root))
    summary = audit(data, first, cards, refs, stats)
    if args.action == "replay":
        f.replay_panel(root, panel, args.cache)
    write(root / "summary.json", data)
    render(root, dict(**data, stats=summary), summary, "factorial.html")
    return 0
