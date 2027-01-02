"""Align each ordered self-test with its isolated run and endpoint witness."""

from ..docking.contract import pin
from ..revision import core
from ..stresstest import audit, study
from ..transferlab.contract import need
from . import projects, transport


def batch(folder, spec, reverse):
    keys = {k + "-" + a for k in spec["order"] for a in spec["program"]["arms"]}
    need(
        not folder.is_symlink()
        and {v.name for v in folder.iterdir()} == {k + ".json" for k in keys},
        "population",
    )
    result = {}
    for k in sorted(keys):
        row = core._read_record(folder / (k + ".json"))
        need(row["reverse"] is reverse and row["policy"] == pin(spec), "run binding")
        result[k] = row
    return result


def native(folder, inputs, base):
    keys = {pin(r["files"]) for r in inputs.values()}
    need(
        not folder.is_symlink()
        and {k.name for k in folder.iterdir()} == {k + ".json" for k in keys},
        "reports",
    )
    cards = {k: core._read_record(folder / (k + ".json")) for k in keys}
    verify_native(cards, inputs, base)
    return cards


def verify_native(cards, inputs, base):
    need(len(cards) == 11 and set(cards) == {pin(v["files"]) for v in inputs.values()}, "versions")
    for name, row in inputs.items():
        card = cards[pin(row["files"])]
        need(
            card["files"] == row["files"] and pin(row["case"]) == pin(projects.CASES[name]),
            "file binding",
        )
        projects.verify_native(base, row["case"], card["reports"])


def match(channel, case, arm, original):
    record = transport.replay(channel, case, arm)
    if record["status"] != "complete":
        return record
    measurements = channel["ledger"]
    points = [entry["args"]["point"] for entry in measurements[1:-1]]
    need(pin(points) == pin(original["trials"][arm]["points"]), "selection trace")
    lookup = {tuple(k): v for k, v in original["samples"]}
    need(
        lookup[study.ORIGIN] == measurements[0]["reply"]["nominal"]
        and all(
            lookup[tuple(m["args"]["point"])] == m["reply"]["margins"] for m in measurements[1:-1]
        ),
        "measurement trace",
    )
    truth = {i for i, v in enumerate(original["expected"]) if v < 0}
    found = set(record["decision"]["violations"])
    labels = study.LABELS[case[0]]
    first = original["trials"][arm]["first"]
    return dict(
        **record,
        missed=[labels[i] for i in sorted(truth - found)],
        false_alarm=[labels[i] for i in sorted(found - truth)],
        escaped=bool(truth and not found),
        first=first,
    )


def assess(spec, runs, blob):
    need(len(runs) == 2 and spec["order"] == list(projects.KEYS), "orders")
    previous = {v["case"][1]: v for v in audit.records(blob) if v["case"][1] in projects.KEYS}
    keys = {k + "-" + a for k in projects.KEYS for a in study.client.ARMS}
    need(all(r.keys() == keys for r in runs), "sessions")
    results = []
    for j, group in enumerate(runs):
        reports = {}
        for key in projects.KEYS:
            case = spec["inputs"][key]["case"]
            orig = previous[key]
            need(pin(projects.CASES[key]) == pin(case) == pin(orig["case"]), "task")
            audit.inspect(orig)
            for arm in study.client.ARMS:
                label = key + "-" + arm
                session = group[label]
                need(session["policy"] == pin(spec) and session["reverse"] is (j == 1), "binding")
                reports[label] = match(session, case, arm, orig)
        results.append(reports)
    done = [v for row in results for v in row.values() if v["status"] == "complete"]
    repeated = sum(
        pin(runs[0][k]["ledger"]) == pin(runs[1][k]["ledger"])
        and results[0][k]["status"] == results[1][k]["status"] == "complete"
        for k in keys
    )
    return dict(
        batches=results,
        attempts=len(keys) * 2,
        complete=len(done),
        calls=sum(v["calls"] for g in results for v in g.values()),
        repeated=repeated,
    )
