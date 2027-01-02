"""Separate public design tools and custodian-only workflows."""

import json
import sys
from pathlib import Path

from ..design.contract import MAX_BYTES
from . import kit, vault
from .workorder import DEV, canonical


def arguments(cmd):
    group = cmd.add_parser("blind", help="Deliver and independently grade three-port products")
    actions = group.add_subparsers(dest="action", required=True)
    for action, help_text in {
        "dev": "Export the public practice kit",
        "prompt": "Write one participant prompt to stdout",
        "answer": "Read a JSON design from stdin and write the four-file delivery",
        "agent": "Run one opt-in, tool-using model on a public kit",
        "baseline": "Run a deterministic participant against a public kit",
        "freeze": "Qualify a private author directory and create a custodian vault",
        "replay": "Regrade the frozen controls privately without issuing a kit",
        "status": "Check the release commitment and return exposure states only",
        "issue": "Expose a product once for a preregistered cohort",
        "retire": "Mark an inspected product as development",
        "grade": "Verify an external submission on T00 or an issued product",
    }.items():
        p = actions.add_parser(action, help=help_text)
        if action in ("answer", "prompt", "baseline", "agent"):
            p.add_argument("kit", type=Path)
        if action == "agent":
            p.add_argument(
                "--live", action="store_true", required=True, help="Allow provider requests"
            )
            p.add_argument("--model", required=True, help="provider:model")
            p.add_argument(
                "--api-protocol", required=True, help="Provider API, recorded before execution"
            )
            p.add_argument(
                "--dsh", action="store_true", help="Use the official DeepSeek key from local dsh"
            )
        if action == "baseline":
            p.add_argument("arm", choices=("fixed", "search"))
        if action == "freeze":
            p.add_argument("author", type=Path)
        if action in ("grade", "issue", "retire"):
            p.add_argument(
                "product", choices=(*vault.IDS, DEV["id"]) if action == "grade" else vault.IDS
            )
        if action == "grade":
            p.add_argument("delivery", type=Path)
        if action in ("grade", "status", "issue", "retire", "replay"):
            p.add_argument("--vault", type=Path, required=action != "grade")
            p.add_argument(
                "--lock",
                type=Path,
                required=action != "grade",
                help="Independent copy of lock.json",
            )
        if action not in ("prompt", "retire", "status", "replay"):
            p.add_argument("--out", type=Path, required=True)


def main(args):
    action = args.action
    if action == "dev":
        kit.write(args.out, kit.bundle(DEV))
    elif action == "freeze":
        print(json.dumps(vault.freeze(args.author, args.out)))
    elif action == "replay":
        print(json.dumps(vault.replay(args.vault, args.lock)))
    elif action == "status":
        print(json.dumps(vault.verify(args.vault, args.lock)))
    elif action == "issue":
        vault.issue(args.vault, args.lock, args.product, args.out)
    elif action == "retire":
        vault.retire(args.vault, args.lock, args.product)
    elif action == "grade":
        from .grade import grade

        task = DEV
        if args.product != DEV["id"]:
            if not args.vault or not args.lock:
                raise ValueError("private_grading_requires_vault_and_lock")
            task = vault.issued_task(args.vault, args.lock, args.product)
        result = grade(task, args.delivery, args.out)
        print(
            json.dumps(
                {k: result.get(k) for k in ("task", "kit", "status", "reason", "gates", "quality")}
            )
        )
        return {"pass": 0, "runtime_error": 2}.get(result["status"], 1)
    else:
        task = vault.read_task(args.kit)
        if action == "agent":
            import asyncio

            from ..models import live_model
            from .participant import run

            provider, sep, model = args.model.partition(":")
            if not sep or not provider or not model:
                raise ValueError("expected provider:model")
            metadata = dict(
                provider=provider,
                model=model,
                api_protocol=args.api_protocol,
                reasoning_effort="provider-default",
            )
            trial = asyncio.run(
                run(task, args.out, lambda: live_model(args.model, dsh=args.dsh), metadata)
            )
            print(json.dumps({k: v for k, v in trial.items() if k != "tools"}))
            return {"delivered": 0, "runtime_error": 2}.get(trial["status"], 1)
        if action == "prompt":
            public = kit.bundle(task)
            print(public["instruction.md"].decode())
            print(public["requirements.json"].decode())
            print(
                "Your caller runs the CAD writer. Return just the complete design.json object without Markdown."
            )
            return 0
        if action == "answer":
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            from .baselines import choose

            raw = canonical(choose(task, args.arm))
        kit.write(args.out, kit.artifacts(task["id"], raw))
    return 0
