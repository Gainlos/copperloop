"""Local development commands. No model, evaluator or author files are needed."""

import json
from pathlib import Path

from ..blind import kit
from ..blind.workorder import DEV, canonical
from .checks import preflight, verify


def fixtures(out: Path):
    """Produce independent T00 examples. The clean control only tests physical checks."""
    from ..blind.baselines import choose

    out.mkdir(parents=True, exist_ok=False)
    names = ("clean", "short", "clearance", "open")
    for name in names:
        design = choose(DEV, "fixed")
        if name in ("short", "clearance"):
            # Run GND through R2.1 or one grid step below it (0.17 mm clearance).
            y = 17 if name == "short" else 18
            design["tracks"][4]["points"] = [[3, 14], [3, y], [12, y], [12, 14], [31, 14], [41, 14]]
        elif name == "open":
            design["tracks"].pop(2)  # R2.2 to J3.1 on A
        kit.write(out / name, kit.artifacts(DEV["id"], canonical(design)))
    return names


def arguments(cmd):
    group = cmd.add_parser("workbench", help="Preflight public T00 deliveries with KiCad 10")
    actions = group.add_subparsers(dest="action", required=True)
    fixture = actions.add_parser("fixtures", help="Generate physical regression examples")
    fixture.add_argument("--out", type=Path, required=True)
    for action, help_text in (
        ("preflight", "Check four saved files in a fresh project"),
        ("verify", "Rerun checks and reject stale evidence"),
    ):
        parser = actions.add_parser(action, help=help_text)
        parser.add_argument("delivery", type=Path)
        parser.add_argument("--kit", type=Path, help="Also validate an exported T00 kit")
        if action == "preflight":
            parser.add_argument("--out", type=Path, required=True)
        else:
            parser.add_argument("run", type=Path)


def main(args):
    if args.action == "fixtures":
        print(json.dumps({"task": DEV["id"], "fixtures": fixtures(args.out)}))
        return 0
    if args.action == "preflight":
        result = preflight(args.delivery, args.out, kit_dir=args.kit)
    else:
        result = verify(args.delivery, args.run, kit_dir=args.kit)
    fields = ("status", "binding_sha256", "checks", "issues", "scope")
    print(json.dumps({key: result[key] for key in fields}, sort_keys=True))
    return int(result["status"] != "clean")
