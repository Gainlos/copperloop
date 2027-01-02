"""Bounded, public product-level simulation study."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubtrial import audit
from ..hubtrial.runner import import_rows
from ..revision import core
from ..transferlab.contract import need
from ..veloboard import runner as board

POLICY = "b8687148e982051fb420477a8fb5d0c773577de5215c1c7cae64b87f6756005f"
ARCHIVE = "e39e3f1c42d64f81db88619dfff1017ee6cfb69deb7d3103fb20c6ed14c56b47"


def inputs(folder):
    p = core._read_record(folder / "protocol.json")
    need(pin(p) == POLICY and p["plan"] == digest((folder / "PLAN.md").read_bytes()), "protocol")
    doc, items = board.load(folder.parent / "v97")
    selected = doc["arms"]["guard"]
    need(
        p["prior"] == board.LOCK
        and p["delivery"] == pin(selected["live"]["files"])
        and p["inputs"] == pin(selected["catalog"]["inputs"])
        and p["image"] == doc["images"][0]
        and p["code"]["audit.py"] == digest(Path(audit.__file__).read_bytes())
        and p["code"]["runner.py"] == digest(Path(board.__file__).read_bytes()),
        "binding",
    )
    return p, doc, items


def summarize(p, trials):
    for i, order in enumerate(p["arm_orders"], 1):
        for arm in order:
            row = trials.get(f"{i}-{arm}")
            need(isinstance(row, dict), "missing trial")
            fields = {"arm", "status", "elapsed_ms", "reward"}
            fields |= {"pair", "hints"} if row["status"] == "scored" else {"phase"}
            if arm == "independent":
                fields.add("binding")
                need(row.get("binding") == p["delivery"], "design")
            need(row.keys() == fields, "unexpected fields")
    summary = audit.summarize(p, trials)
    eligible = [b["rewards"]["independent"] for b in summary["batches"] if b["interpretable"]]
    return dict(
        **summary, eligible=eligible, replicated_score=eligible[0] if summary["repeated"] else None
    )


def read_batch(folder, p):
    for i, order in enumerate(p["arm_orders"], 1):
        for arm in order:
            stamp = core._read_record(folder / "started" / f"{i}-{arm}.json")
            need(stamp == dict(policy=POLICY, arm=arm, batch=i), "attempt identity")
    rows = import_rows(folder / "trials")
    summarize(p, rows)
    return rows


def load(folder):
    p, doc, items = inputs(folder)
    rows = core._read_record(folder / "observed.json")
    need(pin(rows) == ARCHIVE, "result binding")
    return summarize(p, rows), p, doc, items


def arguments(cmd):
    sub = cmd.add_parser(
        "velotrial", help="Inspect the public VP-AUX trial and explore both copper layouts"
    ).add_subparsers(dest="action", required=True)
    for key in ("check", "compare", "board"):
        p = sub.add_parser(key)
        p.add_argument("folder", type=Path)
        if key == "compare":
            p.add_argument("runs", type=Path)
        if key == "board":
            p.add_argument("projects", type=Path, nargs=2, metavar="PROJECT")
            p.add_argument("--out", type=Path, required=True)


def main(args):
    if args.action == "board":
        from .boardview import content

        _, doc, items = inputs(args.folder)
        files = [
            board.verify(args.folder.parent / "v97", path, arm)
            for path, arm in zip(args.projects, board.ARMS, strict=True)
        ]
        need(".." not in args.out.parts, "destination")
        core._fresh(args.out, (args.folder.parent, *args.projects))
        metrics = {k: v["geometry"] for k, v in doc["arms"].items()}
        data = content(*[f["board.kicad_pcb"] for f in files], items, metrics)
        with args.out.open("x", encoding="utf-8") as output:
            output.write(data)
        summary = board.summary(doc)
    else:
        summary, p, _, _ = load(args.folder)
        if args.action == "compare":
            current = summarize(p, read_batch(args.runs, p))
            summary = dict(
                current=current, outcomes_match=pin(summary) == pin(current), adopted=False
            )
    print(json.dumps(summary, sort_keys=True, allow_nan=False))
    return 0
