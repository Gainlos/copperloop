"""Common offline defaults, explicit model opt-in and atomic experiment checkpoints."""

import json
from pathlib import Path

from .models import DEFAULT_MODEL, live_model
from .real.sources import DEFAULT_CACHE


def add_policy_commands(cmd, name, description, tasks, modes):
    parser = cmd.add_parser(name, help=description)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "run", "verify", "replay"):
        item = sub.add_parser(action)
        if action == "replay":
            item.add_argument("summary", type=Path)
        else:
            item.add_argument("--case", choices=tasks, action="append", default=[])
        if action != "list":
            item.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
            item.add_argument("--out", type=Path, default=Path("runs"))
        if action == "run":
            item.add_argument("--mode", choices=(*modes, "all"), default="all")
            item.add_argument("--live", action="store_true", help="Include the language model")
            item.add_argument("--model", help=f"Default {DEFAULT_MODEL}")
            item.add_argument(
                "--dsh", action="store_true", help="Local DeepSeek key, requires --live"
            )

    return sub


def select_policies(args, available, live_modes=("agent",)):
    modes = tuple(m for m in available if m not in live_modes)
    model = None
    if args.action in ("run", "transfer"):
        if not args.live and (args.dsh or args.model or args.mode in live_modes):
            raise ValueError("Add --live to authorize model access")
        if args.live:
            if args.mode not in ("all", *live_modes):
                raise ValueError("Use --live with a model policy or all")
            model = live_model(args.model or DEFAULT_MODEL, dsh=args.dsh)
            modes = available
        if args.mode != "all":
            modes = (args.mode,)
    return modes, model


def checkpoint(root, data, aggregate):
    data["metrics"] = aggregate(data["cases"])
    dest = root / "summary.json"
    temp = dest.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(dest)
