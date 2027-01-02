import json
from pathlib import Path

from . import assessment, audit, grade, spec, study


def arguments(cmd):
    actions = cmd.add_parser(
        "replacement", help="Handle an obsolete indicator across three lots"
    ).add_subparsers(dest="action", required=True)
    for name in ("export", "grade", "controls", "audit", "check", "census"):
        p = actions.add_parser(name)
        if name in ("export", "grade"):
            p.add_argument("task", choices=[spec.KEY])
        if name == "grade":
            p.add_argument("submission", type=Path)
        if name in ("export", "grade", "controls"):
            p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
        if name in ("audit", "check"):
            p.add_argument("archive", type=Path)
        if name not in ("check", "census"):
            p.add_argument("--out", type=Path, required=True)


def main(args):
    try:
        if args.action == "export":
            grade.export(args.demos, args.out, study.assignment("unchanged"))
            return 0
        if args.action == "controls":
            return 0 if study.run(args.demos, args.out) else 2
        if args.action == "grade":
            result = grade.evaluate(args.demos, args.submission, args.out)
            print(result["status"], result.get("failed", result.get("reason", "")))
            return 2 if result["passed"] is None else int(not result["passed"])
        if args.action == "census":
            result = assessment.census()
        elif args.action == "audit":
            result = audit.audit(args.archive, args.out)
        else:
            result = audit.check(args.archive)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result.get("accepted", True) else 1
    except (KeyError, TypeError, IndexError, AttributeError, UnicodeError, OverflowError) as exc:
        raise ValueError("Malformed replacement evidence") from exc
