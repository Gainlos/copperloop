"""CLI for public audit and controlled, single-issue private runs."""

import asyncio
import json
from pathlib import Path


def arguments(cmd):
    group = cmd.add_parser(
        "cohort", help="Verify a paired three-repeat product study or run a fresh private cohort"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for name, text in {
        "freeze": "Write the participant protocol before any request",
        "probe": "Opt in to the four public two-call transport checks",
        "register": "Bind the runner to a successful current probe",
        "issue": "Expose two sealed products once to the registered cohort",
        "run": "Dispatch remaining registered trials with no automatic retries",
        "score": "Grade a closed cohort offline in a private directory",
        "check": "Check the public archive, trial counts and paired statistics",
        "report": "Render a checked public summary to standalone HTML",
    }.items():
        p = actions.add_parser(name, help=text)
        p.add_argument("--lock", type=Path, required=True, help="Independent product lock from v33")
        if name in ("probe", "register", "issue"):
            p.add_argument("--plan", type=Path, required=True)
        if name in ("register", "issue"):
            p.add_argument("--probe", type=Path, required=True)
        if name == "issue":
            p.add_argument("--vault", type=Path, required=True)
        if name in ("issue", "run", "score"):
            p.add_argument("--registration", type=Path, required=True)
        if name in ("check", "report", "score", "run"):
            p.add_argument("root", type=Path)
        if name in ("probe", "issue", "run"):
            p.add_argument(
                "--live",
                action="store_true",
                required=True,
                help="Explicit provider or one-time issuance opt-in",
            )
        if name not in ("check", "run"):
            p.add_argument("--out", type=Path, required=True)


def main(args):
    from . import admission, driver, report, verify

    action = args.action
    if action == "freeze":
        print(admission.freeze(args.lock, args.out))
    elif action == "probe":
        return (
            0 if asyncio.run(admission.probe(args.plan, args.lock, args.out, live=args.live)) else 1
        )
    elif action == "register":
        driver.register(args.plan, args.lock, args.probe, args.out)
    elif action == "issue":
        driver.open_cohort(
            args.plan,
            args.lock,
            args.probe,
            args.registration,
            args.vault,
            args.out,
            live=args.live,
        )
    elif action == "run":
        driver.run(args.root, args.lock, args.registration, live=args.live)
    elif action == "score":
        data = verify.score(args.root, args.lock, args.registration, args.out)
        print(json.dumps(report.overview(data)))
    else:
        try:
            data = report.load(args.root, args.lock)
        except (TypeError, KeyError, IndexError, AttributeError) as exc:
            raise ValueError("invalid_cohort_archive") from exc
        if action == "report":
            report.render(data, args.out)
        print(
            json.dumps(
                dict(
                    **report.overview(data),
                    groups=data["groups"],
                    paired=list(report.pairs(data["trials"])),
                )
            )
        )
    return 0
