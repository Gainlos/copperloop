"""Inspect static circuit families and their independent operating-point traces."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..leverlab import runner as prior
from ..revision import core
from ..transferlab.contract import need
from . import analytic, audit, bench, nodes

LOCK = "18c06fedb20b12f54201d486a6ecfe5e4319918fc3afd395f7c9223f33c4d188"


def code():
    return {
        m.__name__: digest(Path(m.__file__).read_bytes())
        for m in (nodes, analytic, bench, audit, nodes.f)
    }


def read(path, hash_value):
    need(not path.is_symlink() and path.stat().st_size < 1500000, "path")
    buf = path.read_bytes()
    need(digest(buf) == hash_value, "payload")
    return parse(gzip.decompress(buf))


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["plan"] == digest((folder / "PLAN.md").read_bytes())
        and meta["code"] == code()
        and meta["previous"] == prior.LOCK,
        "study",
    )
    table = read(folder / "circuits.json.gz", meta["grid"])
    data = read(folder / "points.json.gz", meta["raw"])
    need([pin(data)] * 2 == meta["replicas"], "repeat")
    out = audit.report(table, data)
    need(pin(out) == pin(meta["summary"]), "report")
    return out, table


def summary(out):
    return dict(
        networks=len(out["networks"]),
        feasible=sum(x["qualified"] > 0 for x in out["networks"]),
        combinations=out["total"],
        passed=out["valid"],
        corners=nodes.COUNT * out["total"],
        readings_per_batch=out["readings"],
        max_nv=max(r["nv"] for r in out["observations"]),
        max_na=max(r["na"] for r in out["observations"]),
        reran_ngspice=False,
    )


def inspect(table, index, design, point=None):
    need(type(index) is int and 1 <= index <= len(nodes.TOPOLOGIES), "network")
    entry = table["networks"][index - 1]
    chosen = entry["chosen"] if design is None else design
    top = entry["top"]
    marks, witnesses = nodes.summarize(chosen, top)
    need([list(chosen), marks, witnesses] in entry["choices"], "design")
    data = dict(
        topology=top,
        resistors_ohm=chosen,
        failures=audit.check.model.failed(marks),
        margins=dict(zip(nodes.f.LABELS, marks, strict=True)),
        points=dict(zip(nodes.f.LABELS, witnesses, strict=True)),
    )
    if point is not None:
        data["sample"] = nodes.inspect(chosen, top, point)
    return data


def arguments(cmd):
    sub = cmd.add_parser(
        "netwindow", help="Check alternative comparator reference networks"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "repeat", "inspect", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("index", type=int)
            p.add_argument("--ohms", nargs=3, type=int)
            p.add_argument("--point", type=int)
        elif name == "compare":
            p.add_argument("raw", type=Path)


def main(a):
    out, table = load(a.folder)
    result = summary(out)
    if a.action == "repeat":
        need(pin(audit.census()) == pin(table), "census")
        result["recomputed"] = True
    elif a.action == "inspect":
        result = inspect(table, a.index, a.ohms, a.point)
    elif a.action == "compare":
        need(not a.raw.is_symlink() and a.raw.stat().st_size < 1000000, "path")
        with gzip.open(a.raw) as fp:
            raw = fp.read(8000000)
            need(len(raw) < 8000000, "size")
        records = parse(raw)
        meta = core._read_record(a.folder / "study.json")
        need(
            pin(records) == meta["replicas"][0] and pin(audit.report(table, records)) == pin(out),
            "external",
        )
        result["matches"] = True
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
