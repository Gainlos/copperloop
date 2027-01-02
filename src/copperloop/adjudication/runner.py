"""Operator interface for fixed-input audits."""

import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..blind_study.admission import write
from ..blind_study.report import require
from . import study


def arguments(cmd):
    root = cmd.add_parser("adjudicate", help="Audit v34 and v35 with an independent RC solver")
    actions = root.add_subparsers(dest="action", required=True)
    for action in ("freeze", "verify", "run", "seal", "check"):
        p = actions.add_parser(action)
        p.add_argument("archive", type=Path, help="v36 audit directory next to v33, v34 and v35")
        if action in {"verify", "run"}:
            p.add_argument("--first", type=Path, required=True, help="Closed v34 sessions")
            p.add_argument("--second", type=Path, required=True, help="Closed v35 sessions")
        if action == "run":
            p.add_argument("--out", type=Path, required=True)
        if action == "seal":
            p.add_argument(
                "runs", type=Path, nargs=2, help="Two independent native run directories"
            )


def main(args):
    archive = args.archive
    if args.action == "freeze":
        write(archive / "lock.json", study.contract(archive))
        print("Locked policy and source digests")
        return 0
    if args.action == "verify":
        rows, _ = study.verify_sources(archive, args.first, args.second)
        print(f"Verified original closures and {len(rows)} deliveries")
        return 0
    if args.action == "run":
        data = study.run(archive, args.first, args.second, args.out)
    else:
        if args.action == "seal":
            a, b = [p / "summary.json" for p in args.runs]
            raw = a.read_bytes()
            require(not a.samefile(b) and raw == b.read_bytes(), "different_replays_required")
            study.validate(archive, parse(raw))
            with (archive / "summary.json").open("xb") as f:
                f.write(raw)
            write(archive / "replay.json", dict(native_summaries=[digest(raw)] * 2))
        data = study.check(archive)
    print(json.dumps({k: data[k] for k in ("transitions", "confusion")}, sort_keys=True))
    return 0
