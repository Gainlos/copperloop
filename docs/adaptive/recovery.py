"""Separate recovery exercise after a fixed historical miss. Offline replay by default."""

import argparse
import asyncio
import json
from pathlib import Path

from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.wrapper import WrapperModel

from copperloop.benchmark.runner import workspace
from copperloop.models import DEFAULT_MODEL, live_model
from copperloop.placement.adaptive import MODE, AdaptivePool
from copperloop.placement.board import prepare_board
from copperloop.placement.dataset import TRADE
from copperloop.placement.memory import build_memory
from copperloop.placement.runner import Problem, result
from copperloop.placement.study import compact, save
from copperloop.placement.study_verify import check_row
from copperloop.placement.transfer import import_plans, replay_policy
from copperloop.placement.transfer_agent import execute
from copperloop.real.sources import DEFAULT_CACHE

HERE = Path(__file__).resolve().parent
TASK = TRADE["P10"]
COUNT = 4


def prefix():
    pilot = json.loads((HERE.parent / "study" / "summary.json").read_bytes())
    row = next(
        r
        for r in pilot["trials"]
        if r["case"] == TASK.id and r["mode"] == "agent_memory" and r["repeat"] == 1
    )
    return row["attempts"][0]


class AfterMiss(WrapperModel):
    """Send only the continuation to the provider. The MCP host measures every step."""

    def __init__(self, model, decision):
        super().__init__(model)
        self.script = iter(
            [
                ToolCallPart("inspect_placement", {}),
                ToolCallPart("retrieve_candidate", {}),
                ToolCallPart("choose_placement", {"decision": decision}),
            ]
        )

    async def request(self, messages, model_settings, model_request_parameters):
        step = next(self.script, None)
        if step is not None:
            return ModelResponse(parts=[step], model_name=self.model_name)
        return await super().request(messages, model_settings, model_request_parameters)


async def run(args):
    if args.dsh and not args.live:
        raise ValueError("--dsh requires --live")
    recorded = None if args.live else json.loads((HERE / "recovery.json").read_bytes())
    if recorded is not None and len(recorded) != COUNT:
        raise ValueError("Incomplete recovery archive")
    root = workspace(args.out)
    _, seeds = import_plans(HERE.parent / "tradeoffs" / "summary.json", [TASK.id])
    source, opens = prepare_board(root, args.cache)
    problem = Problem(root, TASK, source, opens)
    audit = build_memory(problem, root / "history", seeds[TASK.id])
    first = prefix()
    rows = []
    model = live_model(DEFAULT_MODEL, dsh=args.dsh) if args.live else None
    for i in range(COUNT):
        folder = root / f"R{i + 1:02}"
        folder.mkdir()
        pool = AdaptivePool(TASK, audit)
        if args.live:
            outcome = await execute(folder, problem, pool, AfterMiss(model, first["decision"]))
        else:
            old = recorded[i]
            check_row(old, TASK, audit)
            attempts, _, _ = replay_policy(problem, folder, pool, old)
            outcome = attempts, old["error"], old["usage"]
        row = compact(result(TASK.id, MODE, *outcome), i + 1, 1, pool)
        if not row["attempts"] or row["attempts"][0] != first:
            raise ValueError("Scripted prefix differs from the measured reference")
        if recorded is not None and row != recorded[i]:
            raise ValueError("Recovery replay mismatch")
        rows.append(row)
        save(root / "recovery.json", rows)
        print(f"R{i + 1:02} · {row['score']} · {row['error'] or 'complete'}", flush=True)
    print(f"{sum(r['passed'] for r in rows)}/{COUNT} passed")
    return 2 if any(r["error"] for r in rows) else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Pay for four new model continuations")
    parser.add_argument("--dsh", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("runs"))
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    raise SystemExit(asyncio.run(run(parser.parse_args())))
