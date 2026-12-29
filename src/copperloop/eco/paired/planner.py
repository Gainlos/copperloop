"""Bounded paired ECO sessions with exact feedback and no solver-selected moves."""

import json

from pydantic_ai import ModelRetry
from sexpdata import dumps

from ...board import read_board
from ...competition.controller import run_planner
from ...real.sources import copy_rules
from ..runner import write
from . import team
from .engine import prepare, route
from .orders import LIMIT, PAIRS, Proposal, Sites
from .verifier import grade

PROMPT = """You are planning one engineering change on a routed PCB. Call inspect_pair first.
Move BOTH resistors to clear the fixture slots and reconnect all four nets. You choose both
offsets and routing priority. a and b are [dx,dy] integer STEPS of 0.25 mm from the ORIGINAL
first and second resistor centers respectively. Each step is between -8 and 8. Both parts must
move. Positive y goes down. Keep the original angles. Rectangles are [left,top,right,bottom].
Courtyards must not touch fixture slots. New F.Cu routes require 0.2 mm clearance.
You can call probe_sites ONCE before submitting to check up to six pairs of your own offsets
for placement conflicts. This does not predict routing or score. A small translation may make
a large difference. order is a permutation of the four 1-based indices of order.nets.
Each earlier A* route occupies space and may force later routes into a detour or block them.
Channel A uses nets 1 and 2. B uses 3 and 4. Pin coordinates for locked runs show the fixed
reconnection point. Channel length is the SUM of both trace lengths including any fixed
segments. Respect each channel's length cap and the maximum absolute A/B length difference
(skew). Use measured length feedback to lengthen the shorter channel or shorten the longer
one with offsets or priority changes. Every submission starts from the same original board.
You have FOUR submit_pair attempts, including invalid placements. Make one tool call at a time.
Do not repeat a proposal. Stop on a pass or zero remaining; otherwise revise and submit again."""


def instructions(example):
    if not example:
        return PROMPT
    return (
        PROMPT
        + "\nA successful example from a DIFFERENT board (RP2040) was "
        + json.dumps(example)
        + ". Adapt it to this board. Its fixture and pins are different."
    )


def feedback(t, remaining):
    if t["failure"]:
        return dict(**t["failure"], passed=False, remaining=remaining)
    g = t["grade"]
    return dict(
        stage="grade",
        passed=g["passed"],
        remaining=0 if g["passed"] else remaining,
        failed=[k for k, v in g["checks"].items() if not v],
        lengths_mm=g["lengths_mm"],
        skew_mm=g["skew_mm"],
        per_net_mm=[r["length_mm"] for r in g["routes"]],
        outside_mm2=g["outside_mm2"],
        errors=g["errors"],
        opens=g["opens"],
        score=g["score"],
    )


def measure(root, before, order, folder, p):
    folder.mkdir(parents=True)
    result, failure = route(root, order, p)
    grade_record = None
    if result:
        path = folder / "submission.kicad_pcb"
        path.write_text(dumps(result) + "\n", encoding="utf-8")
        copy_rules(before, path)
        grade_record = grade(order, before, path, folder)
    trial = dict(proposal=p.model_dump(), failure=failure, grade=grade_record)
    write(folder / "trial.json", trial)
    return trial


def probe(root, order, sites):
    return dict(placement_problems=[prepare(root, order, s)[2] for s in sites])


def won(t):
    return bool(t["grade"] and t["grade"]["passed"])


async def execute(folder, before, view, model, example=None, *, policy="cold"):
    joint = policy != "cold"
    order = PAIRS[view["order"]["id"]]
    write(folder / "observation.json", view)
    root = read_board(before)
    attempts = []
    replies = []
    checks = []
    inspected = False

    def allowed(name):
        if len(attempts) >= LIMIT or (attempts and won(attempts[-1])):
            return False
        if not inspected:
            return name == "inspect_pair"
        if joint and not checks:
            return name == "search_pair"
        if name == "probe_sites":
            return not joint and not checks and not attempts
        return name == "submit_pair"

    async def process(ctx, call_tool, name, args):
        nonlocal inspected
        if not allowed(name):
            return {"stop": True}
        result = await call_tool(name, args)
        if name == "inspect_pair":
            if result != view:
                raise RuntimeError("MCP observation mismatch")
            inspected = True
            return result
        if name == "search_pair":
            choices = result["choices"]
            if result["goal"] != args["goal"] or not 1 <= len(choices) <= 6:
                raise RuntimeError("MCP search mismatch")
            sites = [Sites(a=c["a"], b=c["b"]) for c in choices]
            response = probe(root, order, sites)
            checks.append(
                dict(search=result, sites=[s.model_dump() for s in sites], reply=response)
            )
            return dict(search=result, **response)
        if name == "probe_sites":
            sites = [Sites.model_validate(s) for s in args["sites"]]
            if result != {"sites": [s.model_dump() for s in sites]} or not 1 <= len(sites) <= 6:
                raise RuntimeError("MCP site mismatch")
            response = probe(root, order, sites)
            checks.append(dict(**result, reply=response))
            return response
        p = Proposal.model_validate(result)
        if p != Proposal.model_validate(args["proposal"]):
            raise RuntimeError("MCP proposal mismatch")
        if any(t["proposal"] == p.model_dump() for t in attempts):
            raise ModelRetry("Change an offset or priority before resubmitting.")
        t = measure(root, before, order, folder / f"{len(attempts) + 1:02}", p)
        attempts.append(t)
        replies.append(feedback(t, LIMIT - len(attempts)))
        if policy == "adaptive" and replies[-1]["remaining"]:
            replies[-1]["advice"] = team.advise(view, checks[0], attempts, replies)
        return replies[-1]

    _, error, usage = await run_planner(
        folder,
        attempts,
        model,
        None,
        team.instructions(PROMPT, policy) if joint else instructions(example),
        view["order"]["prompt"],
        [
            "copperloop.eco.paired.server",
            str(folder / "observation.json"),
            *(["--joint"] if joint else []),
        ],
        allowed,
        process,
        token_limit=32000,
    )
    events = [
        e for e in json.loads((folder / "trace.json").read_bytes()) if e.get("outcome") == "success"
    ]
    returned = [
        e["result"] for e in events if e["tool"] == "submit_pair" and "passed" in e["result"]
    ]
    if replies != returned:
        raise ValueError("Mismatched submission trace")
    if (
        joint
        and checks
        and not any(
            e["tool"] == "search_pair"
            and e["result"] == dict(search=checks[0]["search"], **checks[0]["reply"])
            for e in events
        )
    ):
        raise ValueError("Mismatched search response")
    if (
        not joint
        and checks
        and not any(
            e["tool"] == "probe_sites" and e["result"] == checks[0]["reply"] for e in events
        )
    ):
        raise ValueError("Mismatched placement probe")
    return dict(attempts=attempts, probes=checks, replies=replies, usage=usage, error=error)
