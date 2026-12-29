"""Bounded live ECO benchmark with independent KiCad trials and offline replay."""

import asyncio

from pydantic_ai import ModelRetry

from ..benchmark.runner import workspace
from ..board import read_board
from ..competition.controller import run_planner
from ..models import live_model
from ..trial import kicad_version
from .actions import LIMIT, PROTOCOL, Decision, feedback, measure, observe, passed, validate
from .dataset import ORDERS, VERSION
from .guard import POLICIES, rejection, rejection_reply
from .preflight import geometry
from .runner import export, write

INSTRUCTIONS = """You are responsible for a local engineering change on a routed PCB.
Call inspect_eco once. Read the work order and geometry. Use submit_eco with one decision at
a time. You have at most three submissions, each from the untouched original. Stop after a
pass or zero remaining. If unsuccessful, examine the measurements and change your decision.
For a physical change, the host moves the component as requested. Give edits for both nets
exactly once. keep leaves the old segments untouched. extend lengthens only a straight terminal
segment ending at pad_before, along its existing direction up to pad_after. reroute replaces
the net's tracks with a local A* route. All keep and extend operations precede reroutes.
Reroutes are executed in the order you specify. Each earlier route obstructs later ones.
gap_mm measures the distance from the moved pad envelope to that net's original copper.
A zero gap indicates contact, not a guarantee of passing all checks. A locked segment must
keep its identity and geometry. All segments on a frozen net must be unchanged.
Alternatively, request human review with review_net and empty edits. This leaves the entire
board untouched and is accepted only if the requested move would break the named frozen net.
Passing requires the target, legal geometry, connectivity, DRC, locks and outside-fill limit.
Prefer reusing original copper and short routes. Do not repeat a failed submission."""


def prepare(folder, order, cache):
    folder.mkdir()
    before = export(order, folder, cache)
    observation = observe(read_board(before), order)
    write(folder / "observation.json", observation)
    return before, observation


def submit(folder, before, order, attempts, decision, *, policy=None, facts=None, limit=LIMIT):
    if len(attempts) >= limit:
        raise ValueError("No submissions remaining")
    validate(order, attempts, decision)
    path = folder / f"{len(attempts) + 1:02}"
    trial = rejection(policy, facts, decision.model_dump(mode="json")) if policy else None
    if trial:
        path.mkdir()
    else:
        trial = measure(before, order, decision, path)
    write(path / "attempt.json", trial)
    attempts.append(trial)
    if "conflicts" in trial:
        return rejection_reply(trial, limit - len(attempts))
    return feedback(trial, 0 if passed(trial) else limit - len(attempts))


async def execute(
    folder,
    before,
    order,
    observation,
    model,
    *,
    instructions=INSTRUCTIONS,
    diagnostics=True,
    preflight="off",
    policy=None,
    handoff=None,
):
    attempts = []
    if preflight not in ("off", "optional", "required"):
        raise ValueError("Unknown geometry policy")
    if policy is not None and (
        policy not in POLICIES or preflight != "required" or not diagnostics
    ):
        raise ValueError("Guard policies require preflight and detailed feedback")
    limit = LIMIT
    if handoff is not None:
        from .handoff import instruction

        if policy is None:
            raise ValueError("Recovery requires an ECO guard policy")
        instructions += instruction(handoff)
        limit -= 1
    inspected = False
    facts = None

    def allowed(name):
        if len(attempts) >= limit or (attempts and passed(attempts[-1])):
            return False
        if not inspected:
            return name == "inspect_eco"
        if name == "check_eco_geometry":
            return preflight != "off" and facts is None
        return name == "submit_eco" and (facts is not None or preflight != "required")

    async def process(ctx, call_tool, name, args):
        nonlocal inspected, facts
        if not allowed(name):
            return {"stop": True}
        result = await call_tool(name, args)
        if name == "inspect_eco":
            if result != observation:
                raise RuntimeError("MCP observation mismatch")
            inspected = True
            return result
        if name == "check_eco_geometry":
            if result != geometry(observation):
                raise RuntimeError("MCP geometry mismatch")
            facts = result
            return result
        choice = Decision.model_validate(result)
        if choice != Decision.model_validate(args["decision"]):
            raise RuntimeError("MCP decision mismatch")
        if handoff and choice.model_dump(mode="json") == handoff["decision"]:
            raise ModelRetry("Revise the previous failed proposal.")
        try:
            validate(order, attempts, choice)
        except ValueError as exc:
            raise ModelRetry(str(exc)) from exc
        result = submit(
            folder, before, order, attempts, choice, policy=policy, facts=facts, limit=limit
        )
        if diagnostics:
            return result
        return {key: result[key] for key in ("passed", "remaining")}

    worker = ["copperloop.eco.server", str(folder / "observation.json")]
    if policy == "mask":
        worker.append("--mask")
    return await run_planner(
        folder,
        attempts,
        model,
        None,
        instructions,
        observation["prompt"],
        worker,
        allowed,
        process,
    )


async def run(root, keys, cache, identifier, model):
    data = dict(
        protocol=PROTOCOL, dataset=VERSION, model=identifier, kicad=kicad_version(), rows=[]
    )
    for key in keys:
        order = ORDERS[key]
        folder = root / key
        before, observation = prepare(folder, order, cache)
        attempts, error, usage = await execute(folder, before, order, observation, model)
        row = dict(
            case=key,
            order=order.public(),
            observation=observation,
            attempts=attempts,
            error=error,
            usage=usage,
        )
        write(folder / "result.json", row)
        data["rows"].append(row)
        write(root / "summary.json", data)
        print(
            key,
            [a["grade"]["score"] if a["grade"] else a["issue"] for a in attempts],
            error,
            flush=True,
        )
    return data


def replay(root, data, cache):
    for row in data["rows"]:
        key = row["case"]
        folder = root / key
        order = ORDERS[key]
        before, observation = prepare(folder, order, cache)
        if observation != row["observation"]:
            raise ValueError(f"{key} observation changed")
        reproduced = []
        for attempt in row["attempts"]:
            submit(folder, before, order, reproduced, Decision.model_validate(attempt["decision"]))
        if reproduced != row["attempts"]:
            raise ValueError(f"{key} measured replay mismatch")
        write(folder / "result.json", row)
        print(key, len(reproduced), "matched", flush=True)
    write(root / "summary.json", data)


def main(args, data):
    from .agent_report import report

    root = workspace(args.out)
    if args.action == "run":
        if not args.model.startswith("deepseek:"):
            raise ValueError("ECO live trials require deepseek:MODEL_NAME")
        model = live_model(args.model, dsh=args.dsh)
        keys = list(dict.fromkeys(args.cases or ORDERS))
        data = asyncio.run(run(root, keys, args.cache, args.model, model))
        report(root, data)
        return int(
            any(
                not r["attempts"] or not passed(r["attempts"][-1]) or r["error"]
                for r in data["rows"]
            )
        )
    report(root, data, validate_only=args.action == "replay")
    if args.action == "replay":
        replay(root, data, args.cache)
        report(root, data)
    return 0
