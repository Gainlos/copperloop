"""Local panel projects, proposals and independent physical verification."""

import json
from pathlib import Path

from ..chord import study as hardware
from ..ensemble import orders
from ..revision import core
from ..transferlab.contract import need
from . import archive, intake, session, study
from . import interface as api


def arguments(cmd):
    sub = cmd.add_parser(
        "panel", help="Build your own Chord proposal or run a tool-feedback experiment"
    ).add_subparsers(dest="action", required=True)
    for name in (
        "check",
        "report",
        "drill",
        "inspect",
        "brief",
        "render",
        "serve",
        "recover",
        "preview",
        "grade",
        "verify",
    ):
        p = sub.add_parser(name)
        if name in ("check", "report", "drill", "inspect"):
            p.add_argument("archive", type=Path)
        if name not in ("check", "report", "drill", "recover"):
            p.add_argument("key", choices=orders.GROUPS)
        if name == "inspect":
            p.add_argument("--arm", choices=session.ARMS, default="counterexample")
        if name == "verify":
            p.add_argument("--receipt", type=Path, required=True)
            p.add_argument("--sha256", required=True)
        if name in ("recover", "preview", "grade", "verify"):
            p.add_argument("project", type=Path)
        if name == "render":
            p.add_argument("design", type=Path)
        if name in ("report", "drill", "render", "serve", "grade"):
            p.add_argument("--out", type=Path, required=True)


def preset():
    from ..lineage.runtime import ORIGIN

    return ORIGIN


def run(a):
    if hasattr(a, "out"):
        need(".." not in a.out.parts, "output_path")
        core._fresh(
            a.out, tuple(getattr(a, k) for k in ("project", "design", "archive") if hasattr(a, k))
        )
    if a.action == "drill":
        archive.pinned(a.archive)
        return archive.audit(study.run(a.archive, a.out))["totals"]
    if hasattr(a, "archive"):
        summary, records = archive.load(a.archive)
        if a.action == "inspect":
            return dict(
                result=summary["decisions"][a.arm][a.key],
                transcript=records["sessions"][a.key + "-" + a.arm],
            )
        if a.action == "report":
            from .dashboard import render

            with a.out.open("x", encoding="utf-8") as sink:
                sink.write(render(summary))
        return summary["totals"]
    if a.action == "recover":
        return intake.read(api.directory(a.project))
    groups = orders.pairs(a.key)
    if a.action == "brief":
        return api.brief(groups)
    if a.action == "serve":
        from .tools import Desk

        Desk(groups, a.out).run(transport="stdio")
        return None
    if a.action == "render":
        need(
            a.design.is_file() and not a.design.is_symlink() and a.design.stat().st_nlink == 1,
            "design_file",
        )
        with a.design.open("rb") as f:
            design = api.request(f.read(api.MAX_FILE + 1))
        files = api.make(groups, design)
        core._write_snapshot(a.out, files)
        need(api.directory(a.out) == files, "copy_changed")
        return api.describe(groups, files)
    files = api.directory(a.project)
    if a.action == "preview":
        return api.describe(groups, files)
    if a.action == "verify":
        need(
            not a.receipt.is_symlink()
            and a.receipt.is_file()
            and a.receipt.stat().st_size < 1_000_000,
            "receipt_file",
        )
        receipt = core._read_record(a.receipt)
        need(
            hardware.pin(receipt) == a.sha256
            and set(receipt) == {"groups", "image", "result", "record"}
            and receipt["image"] == preset()
            and hardware.pin(receipt["groups"]) == hardware.pin(groups),
            "receipt_binding",
        )
        measured = api.score(groups, files, receipt["record"])
        need(hardware.pin(measured) == hardware.pin(receipt["result"]), "receipt_result")
        return dict(result=measured, native=False, receipt=a.sha256)
    image = preset()
    answer = api.execute(groups, files, image)
    # Do not credit a different directory left behind after an otherwise valid check.
    need(api.directory(a.project) == files, "input_changed")
    receipt = dict(image=image, groups=groups, **answer)
    core._write_record(a.out, receipt)
    return dict(result=answer["result"], native=True, receipt=hardware.pin(receipt))


def main(args):
    reply = run(args)
    if reply is None:
        return 0
    print(json.dumps(reply, allow_nan=False, sort_keys=True))
    return 2 if args.action in ("grade", "verify") and reply["result"]["status"] != "pass" else 0
