"""Inspect captured files, render comparisons and re-audit a fresh pair of runs."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import native
from ..netwindow import runner as window
from ..revision import core
from ..transferlab.contract import need
from . import build, evidence, recover

LOCK = "1c4c8a5edfdde123d8d5df0717679186c4fe416ebc3eb4ea9dc63e139da83d9a"


def protocol(folder):
    return dict(
        fixture=recover.fixture.LOCK,
        sweep=window.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        code={
            m.__name__: digest(Path(m.__file__).read_bytes())
            for m in (build, evidence, recover, native)
        },
    )


def verify(folder, record):
    need(record["protocol"] == protocol(folder), "protocol")
    study = record["deliveries"]
    need(study["replicas"] == [pin(study["batch"])] * 2 and len(study["controls"]) == 15, "replay")
    ref, _ = window.load(folder.parent / "v104")
    rows = evidence.rows(study["batch"], ref)
    need(pin(rows) == study["rows"], "rows")
    return rows


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(pin(meta) == LOCK, "binding")
    return meta, verify(folder, meta)


def summary(rows):
    return dict(
        versions=len(rows),
        batches=2,
        native_checks=len(rows) * 4,
        electrically_passing=[r["key"] for r in rows if min(r["margins"]) >= 0],
        electrically_rejected=[r["key"] for r in rows if min(r["margins"]) < 0],
        max_warnings={
            x["version"]: max(r["native"][i]["warnings"] for r in rows)
            for i, x in enumerate(rows[0]["native"])
        },
        reran_native=False,
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "netboard", help="Check saved alternative threshold circuits"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "report", "read", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("key")
        if name == "report":
            p.add_argument("--out", type=Path, required=True)
        if name in ("compare", "read"):
            p.add_argument("source", type=Path)
            if name == "compare":
                p.add_argument("first", type=Path)
                p.add_argument("second", type=Path)
            else:
                p.add_argument("project", type=Path)


def main(a):
    meta, rows = load(a.folder)
    result = summary(rows)
    if a.action == "inspect":
        entries = [r for r in rows if r["key"] == a.key]
        need(len(entries) == 1, "key")
        result = entries[0]
    elif a.action == "report":
        from .view import content

        core._fresh(a.out, (a.folder.parent,))
        need(".." not in a.out.parts, "target")
        page = content(rows)
        with a.out.open("x", encoding="utf-8") as f:
            f.write(page)
    elif a.action in ("read", "compare"):
        source, stock = recover.source(a.folder.parent, a.source)
        if a.action == "compare":
            ref, _ = window.load(a.folder.parent / "v104")
            fresh = evidence.evaluate(a.first, a.second, source, stock, ref)
            result["matches"] = pin(meta["deliveries"]) == pin(fresh)
            result["adopted"] = False
        else:
            need(
                not a.project.is_symlink() and {p.name for p in a.project.iterdir()} == set(source),
                "project",
            )
            for path in a.project.iterdir():
                need(
                    not path.is_symlink()
                    and path.is_file()
                    and path.stat().st_nlink == 1
                    and path.stat().st_size <= 500000,
                    "file",
                )
            files = {p.name: p.read_bytes() for p in a.project.iterdir()}
            info = recover.inspect(files, source, stock)
            match = [
                k
                for k, rec in meta["deliveries"]["batch"].items()
                if pin(rec["check"]) == pin(info)
            ]
            result = dict(recovered=info, archive_match=match, reran_native=False)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
