"""Audit search-order effects separately from running the original strategy."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..crossmeter import archive
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import orders, results, theory

POLICY = "a2b6fcd12e43c492f58159c18320b6ec3708946898ba212ac002c8f05a135118"
LOCK = "52a27be2dbdfb04fa71187cd18c086a8cfd6b36df84fc90225ce0bc2e1fef5f9"


def load(folder):
    spec = core._read_record(folder / "protocol.json")
    meta = core._read_record(folder / "study.json")
    need(
        pin(spec) == POLICY
        and spec["parent"] == archive.LOCK
        and spec["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "protocol",
    )
    need(
        pin(meta) == LOCK and meta["analysis"] == digest(Path(results.__file__).read_bytes()),
        "results",
    )
    for name, v in spec["code"].items():
        need(digest(Path(__file__).with_name(name).read_bytes()) == v, "code")
    path = folder / "permutations.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 1000000, "size")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "observations")
    data = parse(gzip.decompress(buf))
    actual = results.report(data["expected"], data["samples"], meta["summary"]["frozen"])
    need(pin(actual) == pin(meta["summary"]), "summary")
    return actual, data


def inspect(data, series, number):
    need(type(number) is int and 0 <= number < orders.N, "sample")
    start = orders.seed(series, number)
    order = orders.ordering(series, start)
    measures = data["samples"][series][number]
    return dict(
        series=series,
        sample=number,
        seed=start,
        first=order[: orders.BUDGET],
        functional=27 + sum(measures[0]),
        minimal=27 + sum(measures[1]),
        by_count=measures,
    )


def verify(folder, *, repeat=False):
    actual, data = load(folder)
    _, _, source = archive.load(folder.parent / "v90")
    groups = orders.population(source)
    need(pin(orders.original(groups, source["grid"])) == pin(actual["frozen"]), "historical trace")
    expected = theory.estimate(groups, orders.COUNTS, orders.BUDGET)
    need(pin(expected) == pin(data["expected"]), "recursion")
    if repeat:
        for series in orders.FAMILIES:
            need(
                pin(orders.simulate(groups, series)) == pin(data["samples"][series]), "permutations"
            )
    return actual


def arguments(cmd):
    sub = cmd.add_parser("orderlab", help="Audit random-order effects in search").add_subparsers(
        dest="action", required=True
    )
    for action in ("check", "inspect", "repeat", "summary"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("family", choices=orders.FAMILIES)
            p.add_argument("number", type=int)


def main(a):
    if a.action in ("check", "repeat"):
        value = verify(a.folder, repeat=a.action == "repeat")
    else:
        value, data = load(a.folder)
        if a.action == "inspect":
            value = inspect(data, a.family, a.number)
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
