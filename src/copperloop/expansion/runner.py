"""Portable public input and verification for the second supply connector."""

import json
from pathlib import Path

from ..design.contract import LOCATIONS, PORTS, endpoints
from ..functional.grade import write_json
from . import spec


def drawing():
    board = spec.base()
    nets = PORTS | board["netlist"] | {"J3": ["B", "GND"]}
    items = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 -4 48 33" width="1152" height="792">',
        "<title>P01 · Original routes and required accessory connector</title>",
        '<rect x="-2" y="-4" width="48" height="33" fill="#fbfbf5"/>',
        '<rect width="44" height="26" rx=".06" fill="#e9f3ef" stroke="#173837" stroke-width=".08"/>',
        '<g fill="#183634" font-family="monospace" font-size=".55">',
        '<text y="-2.4" font-size=".92" font-weight="bold">P01   /   SENSOR RAIL EXTENSION</text>',
        '<text y="-1.25">TOP VIEW    GRID 1.27 mm    X RIGHT / Y DOWN    NEW J3 SHOWN DASHED</text>',
    ]
    for i in range(45):
        if i % 4 == 0:
            items.append(f'<text x="{i}" y="27" text-anchor="middle">{i}</text>')
        for j in range(27):
            if i == 0 and j % 2 == 0:
                items.append(f'<text x="-0.5" y="{j + 0.16}" text-anchor="end">{j}</text>')
            if 0 < i < 44 and 0 < j < 26:
                items.append(f'<circle cx="{i}" cy="{j}" r=".036" fill="#8baaa4"/>')
    for line in board["tracks"]:
        coords = " ".join(f"{x},{y}" for x, y in line["points"])
        items.append(
            f'<polyline points="{coords}" fill="none" stroke="#af5124" stroke-width=".315"/>'
        )
    for r, loc in (LOCATIONS | board["place"] | {"J3": spec.J3}).items():
        (x, y), (u, v) = ends = endpoints(*loc)
        attr = 'stroke="#126eb0" stroke-dasharray=".3 .2"' if r == "J3" else 'stroke="#163733"'
        items.append(
            f'<rect x="{x - 1}" y="{y - 1}" width="{u - x + 2}" height="{v - y + 2}" rx=".24" fill="#ffffff" fill-opacity=".7" {attr} stroke-width=".09"/>'
        )
        title = r + "  " + board["bom"].get(r, "")
        items.append(f'<text x="{(x + u) / 2}" y="{y - 1.45}" text-anchor="middle">{title}</text>')
        for (a, b), n in zip(ends, nets[r], strict=True):
            items.append(f'<circle cx="{a}" cy="{b}" r=".7087" fill="#15443b"/>')
            items.append(
                f'<text x="{a}" y="{b + 0.14}" text-anchor="middle" fill="white" font-size=".39">{n}</text>'
            )
    return "".join(items + ["</g></svg>"])


def export(out):
    from .physical import create

    out.mkdir(parents=True, exist_ok=False)
    (out / "project").mkdir()
    create({}, out / "project")
    write_json(out / "requirements.json", spec.public())
    write_json(out / "patch.json", {})
    (out / "instruction.md").write_bytes(Path(__file__).with_name("instruction.md").read_bytes())
    (out / "interface.svg").write_text(drawing(), encoding="utf8")


def arguments(cmd):
    group = cmd.add_parser(
        "expansion", help="Extend a functioning two-stage sensor supply under shared load"
    )
    actions = group.add_subparsers(dest="action", required=True)
    for action in (
        "export",
        "grade",
        "grade-reviewed",
        "check-grade",
        "controls",
        "census",
        "audit",
        "check",
        "refine",
        "check-refined",
        "sensitivity",
    ):
        p = actions.add_parser(action)
        if action in ("export", "grade", "grade-reviewed"):
            p.add_argument("task", choices=(spec.KEY,))
        if action in ("grade", "grade-reviewed"):
            p.add_argument("patch", type=Path)
        if action in ("controls", "census"):
            p.add_argument("--workers", type=int, choices=(1, 2), default=1)
        if action in ("audit", "check", "refine", "check-refined", "check-grade", "sensitivity"):
            p.add_argument("archive", type=Path)
        if action in ("check-refined", "sensitivity"):
            p.add_argument(
                "--source",
                type=Path,
                help="Original compact archive, defaults to the parent folder",
            )
        if action == "audit":
            p.add_argument("--census", action="store_true")
        if action not in ("check", "check-refined", "check-grade"):
            p.add_argument("--out", required=True, type=Path)


def main(args):
    if args.action == "export":
        export(args.out)
        return 0
    if args.action in ("grade-reviewed", "check-grade"):
        from . import reviewed

        try:
            if args.action == "check-grade":
                r = reviewed.check(args.archive)
            else:
                r = reviewed.evaluate(args.patch, args.out)
        except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError) as exc:
            raise ValueError("Invalid reviewed submission") from exc
        print(
            json.dumps(
                {
                    k: r.get(k)
                    for k in (
                        "task",
                        "first_status",
                        "status",
                        "passed",
                        "changes",
                        "unstable",
                        "reason",
                    )
                }
                | {"reviewed_points": len(r.get("probes", []))},
                allow_nan=False,
            )
        )
        if args.action == "check-grade":
            return 0
        return 2 if r["passed"] is None else int(not r["passed"])
    if args.action == "grade":
        from .grade import evaluate

        r = evaluate(args.patch, args.out)
        print(json.dumps({k: r.get(k) for k in ("task", "passed", "status", "reason")}))
        return 2 if r["passed"] is None else int(not r["passed"])
    if args.action in ("controls", "census"):
        from .study import run

        return run(args.out, args.workers, census=args.action == "census")
    from .audit import audit, check

    try:
        if args.action == "sensitivity":
            from . import sensitivity

            data = sensitivity.build(args.archive, out=args.out, source=args.source)
            print(json.dumps({k: v for k, v in data.items() if k != "subsets"}, allow_nan=False))
            return 0
        if args.action in ("refine", "check-refined"):
            from .precision import review

            result = review(
                args.archive,
                out=args.out if args.action == "refine" else None,
                source_archive=getattr(args, "source", None),
            )
            print(json.dumps({k: v for k, v in result.items() if k != "reviewed"}))
            return int(not result["accepted"])
        result = (
            check(args.archive)
            if args.action == "check"
            else audit(args.archive, args.out, census=args.census)
        )
    except (KeyError, TypeError, IndexError, AttributeError, EOFError) as exc:
        raise ValueError("Malformed coupled supply archive") from exc
    print(json.dumps({k: v for k, v in result.items() if k not in ("trials", "passing_options")}))
    return int(not result["accepted"])
