"""Anonymised next-step choices at the first disagreement of two frozen ECO solvers."""

import asyncio
import json
import re
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, UsageLimits

from ...benchmark.runner import workspace
from ...models import live_model
from ..report import render
from ..runner import write
from . import bilateral, search, stress, translate
from .report import require
from .runner import replay_case

PROTOCOL = "eco-referee-0.7.18"
ARMS = ("coupling", "translate")
PROMPT = """Choose the next step for two movable PCB components A and B.
Both candidates are untested and lead to different deterministic recovery policies.
Choose the policy most likely to finish a legal board within the remaining submissions.
The six initial placement probes were all blocked. History lists actual failed placements,
including counts of distinct fixed neighbours and copper conflicts per mover.
Offsets are integer grid steps from the original positions, positive y down.
Rectangles are [left, top, right, bottom] in mm. Estimate includes fixed copper and may
miss detours. Each channel must meet the length cap and the absolute length difference
limit. Route order lists nets 1,2 for A and 3,4 for B, routed sequentially.
Use the choose tool once with X or Y and the most relevant evidence category."""
SETTINGS = {
    "max_tokens": 200,
    "temperature": 0,
    "timeout": 35,
    "extra_body": {"thinking": {"type": "disabled"}},
}


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice: Literal["X", "Y"]
    evidence: Literal["displacement", "collisions", "separation", "length", "skew", "order"]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prompt_sha256: str
    choice: Choice
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(data):
    return sha256(encode(data).encode()).hexdigest()


def card(view, history, actions):
    """Only public geometry, failed placements and two as-yet unmeasured actions."""
    order = view["order"]
    names = [r[0] for r in order["start"]]
    failures = []
    for p, reply in history:
        require(reply["stage"] == "placement", "expected failed placements")
        problems = reply["problems"]
        hits = translate.collisions(view, problems)
        failures.append(
            dict(
                **p,
                fixed=[sum(m == ref for m, _ in hits) for ref in names],
                copper=[
                    sum(m == ref for m, _, _ in problems.get("pad_clearance", [])) for ref in names
                ],
            )
        )
    lengths = [{x.offset: round(x.length, 4) for x in search.options(view, i)} for i in range(2)]
    moves = [
        dict(**a, estimate_mm=[lengths[i][tuple(a[m])] for i, m in enumerate(("a", "b"))])
        for a in actions
    ]
    return dict(
        grid_mm=order["grid_mm"],
        cap_mm=order["length"],
        skew_limit_mm=order["skew"],
        bodies=[[round(x, 6) for x in b] for b in view["bodies"]],
        slots=order["slots"],
        remaining=history[-1][1]["remaining"],
        failures=failures,
        moves=moves,
    )


def cases(panel, stats):
    """One card per unique public decision, independent of its frequency or outcome."""
    cards = {}
    refs = []
    for g in stats["groups"]:
        k, i, n = g["case"], g["index"], g["diverged_at"]
        c = panel["cases"][k]
        ref = dict(case=k, index=i, submission=n, card=None)
        refs.append(ref)
        if not n:
            continue
        a, b = c["rows"][2 * i - 2 : 2 * i]
        prefix = [
            (t["proposal"], r)
            for t, r in zip(a["attempts"][: n - 1], a["replies"][: n - 1], strict=True)
        ]
        moves = [stress.decision(c["view"], a["probes"][0], arm, prefix) for arm in ARMS]
        require(moves == [r["attempts"][n - 1]["proposal"] for r in (a, b)], "next proposal")
        facts = card(c["view"], prefix, moves)
        code = digest(facts)
        cards[code] = facts
        ref.update(card=code, gate=int(len(bilateral.involved(c["view"], prefix)) == 2))
    return cards, refs


def prompt(facts, swap):
    public = dict(facts)
    moves = public.pop("moves")
    return encode(dict(**public, X=moves[swap], Y=moves[1 - swap]))


def schedule(cards):
    # Alternate which order is evaluated first. Never join the two conversations.
    for phase in (0, 1):
        for i, (code, facts) in enumerate(sorted(cards.items())):
            swap = (phase + i) % 2
            yield code, swap, prompt(facts, swap)


async def request(model, text):
    from pydantic_ai import ToolOutput

    agent = Agent(
        model,
        output_type=ToolOutput(Choice, name="choose"),
        instructions=PROMPT,
        model_settings=SETTINGS,
        retries=0,
    )
    async with asyncio.timeout(45):
        result = await agent.run(text, usage_limits=UsageLimits(request_limit=1))
    usage = result.usage
    return Answer(
        prompt_sha256=digest(text),
        choice=result.output,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
    ).model_dump()


PANEL_HASH = "b272fefff823043cad8ff1fe8327b71cfaee4c7a8616ff95a302bfda6efd009c"
METHODS = ("coupling", "translate", "both_hit", "native", "swapped", "consensus")


def design(panel, cards):
    return dict(
        source=digest(panel),
        instructions=PROMPT,
        settings=SETTINGS,
        schema=Choice.model_json_schema(),
        methods=list(METHODS),
        prompts=[
            dict(card=code, swap=swap, sha256=digest(text)) for code, swap, text in schedule(cards)
        ],
        budget=dict(requests=2 * len(cards), per_prompt=1, **panel["design"]["limits"]),
    )


def analyse(data, cards, refs, stats):
    require(len(data["answers"]) == len(cards) * 2, "incomplete paired answers")
    decisions = {code: {} for code in cards}
    usage = dict(input_tokens=0, output_tokens=0)
    for (code, swap, text), record in zip(schedule(cards), data["answers"], strict=True):
        a = Answer.model_validate(record)
        require(a.prompt_sha256 == digest(text), "changed anonymous prompt")
        decisions[code][swap] = int(a.choice.choice == "Y") ^ swap
        for k in usage:
            usage[k] += record[k]

    rows = []
    for ref, g in zip(refs, stats["groups"], strict=True):
        code = ref["card"]
        native, swapped = (decisions[code][i] for i in (0, 1)) if code else (0, 0)
        gate = ref.get("gate", 0)
        consensus = native if native == swapped else gate
        policies = dict(zip(METHODS, (0, 1, gate, native, swapped, consensus), strict=True))
        picked = {k: ARMS[i] for k, i in policies.items()}
        rows.append(
            dict(
                **ref,
                selected=picked,
                passed={arm: g[arm]["passed"] for arm in ARMS},
                attempts={arm: g[arm]["attempts"] for arm in ARMS},
            )
        )

    def totals(group):
        return {
            m: dict(
                passed=sum(r["passed"][r["selected"][m]] for r in group),
                attempts=sum(r["attempts"][r["selected"][m]] for r in group),
            )
            for m in METHODS
        }

    groups = {code: [r for r in rows if r["card"] == code] for code in cards}
    return dict(
        rows=rows,
        totals=totals(rows),
        usage=usage,
        boards={k: totals([r for r in rows if r["case"] == k]) for k in stats["boards"]},
        flipped=[code for code, d in decisions.items() if d[0] != d[1]],
        unique={code: totals(group) for code, group in groups.items()},
    )


def audit(data, panel, cards, refs, stats):
    require(
        data["protocol"] == PROTOCOL and data["design"] == design(panel, cards), "changed design"
    )
    require(re.fullmatch(r"deepseek:[\w.\-]+", data["model"]), "expected DeepSeek model")
    return analyse(data, cards, refs, stats)


async def collect(model, cards, root):
    answers = []
    for i, (_, _, text) in enumerate(schedule(cards), 1):
        answer = await request(model, text)
        answers.append(answer)
        write(root / f"answer-{i:02}.json", answer)
        print("Decision", i, "of", len(cards) * 2, flush=True)
    return answers


def load_panel(path, *, jobs=1):
    panel = json.loads(path.read_bytes())
    require(digest(panel) == PANEL_HASH, "expected complete frozen v0.7.16 panel")
    stats = stress.audit(panel, jobs=jobs)
    cards, refs = cases(panel, stats)
    return panel, cards, refs, stats


def replay_panel(root, panel, cache):
    with ProcessPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(
                replay_case,
                root / k,
                k,
                c["view"],
                dict(sweep=[], copy=None),
                c["rows"],
                cache,
            )
            for k, c in panel["cases"].items()
        ]
        for job in jobs:
            job.result()


def main(args, prior):
    root = workspace(args.out)
    panel, cards, refs, stats = load_panel(args.panel, jobs=args.audit_jobs)
    data = prior
    if not data:
        data = dict(protocol=PROTOCOL, model=args.model, design=design(panel, cards))
        write(root / "design.json", data)
        if not args.live:
            write(root / "cards.json", cards)
            print("Anonymous cards prepared. Add --live for", len(cards) * 2, "model requests.")
            return 0
        if not re.fullmatch(r"deepseek:[\w.\-]+", args.model):
            raise ValueError("Expected deepseek:MODEL")
        data["answers"] = asyncio.run(collect(live_model(args.model, dsh=args.dsh), cards, root))
    summary = audit(data, panel, cards, refs, stats)
    if args.action == "replay":
        replay_panel(root, panel, args.cache)
    write(root / "summary.json", data)
    render(root, dict(**data, cards=cards, stats=summary), summary, "referee.html")
    return 0
