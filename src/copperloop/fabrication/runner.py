"""Two-layer CAM instrument, separate from product acceptance."""

import json
from pathlib import Path

from ..functional.grade import write_json
from ..suite.pack import require
from . import audit, export


def arguments(cmd):
    group = cmd.add_parser(
        "fabrication", help="Rebuild and independently inspect through-hole Gerbers"
    )
    sub = group.add_subparsers(dest="action", required=True)
    for name in ("grade", "controls", "audit", "check"):
        p = sub.add_parser(name)
        if name == "grade":
            p.add_argument("task", choices=tuple(export.TASKS))
            p.add_argument("proposal", type=Path)
        if name in ("audit", "check"):
            p.add_argument("archive", type=Path)
        if name != "check":
            p.add_argument("--out", type=Path, required=True)


def main(args):
    try:
        if args.action == "controls":
            return export.generate(args.out)
        if args.action == "grade":
            version = export.version()
            path = args.proposal
            require(not path.is_symlink() and path.is_file(), "Expected a design file")
            with path.open("rb") as src:
                raw = src.read(32769)
            require(len(raw) <= 32768, "Design exceeds input size limit")
            record = export.run_one(args.task, raw, args.out)
            if record["status"] != "plotted":
                print(json.dumps(record))
                return 2 if record["status"] == "runtime_error" else 1
            report = audit.evaluate(audit.load(args.out, record, raw))
            write_json(
                args.out / "fabrication.json",
                dict(protocol=export.PROTOCOL, kicad=version, **report),
            )
            print(json.dumps(report))
            return int(not report["passed"])
        result = (
            audit.check(args.archive)
            if args.action == "check"
            else audit.compile_run(args.archive, args.out)
        )
        print(json.dumps({k: v for k, v in result.items() if k not in ("trials", "mutations")}))
        return int(not result["complete"])
    except (KeyError, IndexError, AttributeError, TypeError, ArithmeticError) as exc:
        raise ValueError("Malformed fabrication evidence") from exc
