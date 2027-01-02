"""Compare protocol bytes, decisions, project receipts and independent endpoint grades."""

from ..docking.contract import pin
from ..lineage import gateway
from ..revision import core
from ..testrepair import audit as earlier
from ..transferlab.contract import need
from . import batch, service


def exchange(row, case, arm):
    channel = row["transport"]
    trace = channel["trace"]
    calls = row["ledger"]
    need(type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= 0 and len(calls) <= 30, "timing")
    office = service.Bench(case)
    decision = batch.agent.act(office.ask, arm)
    need(pin(office.ledger[: len(calls)]) == pin(calls), "client trace")
    if "issue" in channel:
        need(row["delivery"] is None and set(channel) == {"issue", "trace"}, "rejected")
        return None
    need(
        len(calls) == len(office.ledger) and pin(decision) == pin(channel["submission"]), "complete"
    )
    env = dict(
        empty=True,
        modules=sorted(batch.bundle(arm)),
        package=False,
        project=False,
        readable=[],
        uid=65532,
    )
    need(
        pin(env) == pin(channel["environment"])
        and trace["phase"] == "done"
        and trace["closed"] is True
        and trace["exit"] == 0,
        "environment",
    )
    packets = channel["packets"]
    need(
        len(packets) == len(calls) + 3
        and packets[1] == 0
        and packets.count(0) == 1
        and len(calls) == trace["attempts"] == trace["returned"],
        "packet count",
    )
    need(
        trace["sent"] == [len(gateway.wire(dict(mode="mcp"))), *[n for n in packets if n]]
        and len(trace["received"]) == len(calls) + 5
        and trace["received"][0] == len(gateway.wire(dict(environment=env)))
        and trace["received"][-1] == len(gateway.wire(dict(submission=decision)))
        and all(type(n) is int and 0 < n <= gateway.CAP for n in trace["sent"] + trace["received"]),
        "wire",
    )
    queries = [
        dict(
            name=t["name"],
            args=t["args"],
            response=pin(t["reply"]),
            size=len(gateway.wire(t["reply"])),
        )
        for t in calls
    ]
    need(pin(queries) == pin(channel["queries"]), "transport")

    return dict(
        answer=decision,
        events=[
            [r["args"]["levels"], r["args"]["point"], r["reply"]["margins"]] for r in calls[1:-1]
        ],
    )


def capture(spec, source, root, folders):
    stored = {}
    for job in spec["inputs"].values():
        files = core._read_snapshot(root / pin(job["files"]), job["files"])
        case = batch.read(job["case"], source, files)
        need(pin(case) == pin(job["case"]), "initial")
        stored[pin(job["files"])] = job
    labels = {k + "-" + m for k in service.KEYS for m in service.METHODS}
    logs = []
    for folder in folders:
        need(not folder.is_symlink() and {p.name for p in folder.iterdir()} == labels, "trials")
        output = {}
        for label in sorted(labels):
            path = folder / label
            need(not path.is_symlink(), "trial path")
            entry = core._read_record(path / "trial.json")
            result = entry["delivery"]
            names = {"trial.json", "project"} if result else {"trial.json"}
            need({f.name for f in path.iterdir()} == names, "handoff")
            if result:
                files = core._read_snapshot(path / "project", result["files"])
                actual = batch.read(result["case"], source, files)
                need(pin(actual) == pin(result["case"]), "stock")
                stored[pin(result["files"])] = result
            output[label] = entry
        logs.append(output)
    return logs, stored


def native(folder, known, base):
    need(
        not folder.is_symlink()
        and {p.name for p in folder.iterdir()} == {k + ".json" for k in known},
        "native files",
    )
    cards = {k: core._read_record(folder / (k + ".json")) for k in known}
    for key, row in cards.items():
        need(key == pin(row["files"]), "native binding")
        batch.projects.verify_native(base, known[key]["case"], row["reports"])
    return cards


def outcomes(spec, logs, prior):
    previous = {
        case[1]: (case, records) for case, records in earlier.rows(prior) if case[1] in service.KEYS
    }
    rounds = []
    needed = set()
    need(len(logs) == 2 and len(previous) == len(service.KEYS), "batches")
    for i, group in enumerate(logs):
        need(len(group) == len(service.KEYS) * len(service.METHODS), "population")
        reports = {}
        for key in service.KEYS:
            case, records = previous[key]
            job = spec["inputs"][key]
            need(pin(job["case"]) == pin(case), "identity")
            needed.add(pin(job["files"]))
            for arm in service.METHODS:
                name = key + "-" + arm
                trial = group[name]
                need(trial["protocol"] == pin(spec) and trial["reverse"] is (i == 1), "protocol")
                record = exchange(trial, case, arm)
                if record is None:
                    reports[name] = dict(status="error", issue=trial["transport"]["issue"])
                    continue
                need(pin(record) == pin(records["28/" + arm]), "offline reference")
                result = earlier.grade(case, record, arm, service.BUDGET)
                outcome = trial["delivery"]
                need((outcome is None) == bool(result["review"]), "missing or extra handoff")
                if outcome:
                    final = service.cases.parts(case[0], record["answer"]["levels"])
                    need(pin(outcome["case"]) == pin((*case[:2], final)), "actual parts")
                    unchanged = final == case[2]
                    need((outcome["files"] == job["files"]) == unchanged, "modification")
                    needed.add(pin(outcome["files"]))
                    status = (
                        "escape" if result["escaped"] else "retained" if unchanged else "repaired"
                    )
                else:
                    status = "no_solution" if result["impossible"] else "unresolved"
                reports[name] = dict(status=status, grade=result)
        rounds.append(reports)
    repeated = sum(
        pin(logs[0][k]["ledger"]) == pin(logs[1][k]["ledger"])
        and pin(logs[0][k]["delivery"]) == pin(logs[1][k]["delivery"])
        and rounds[0][k]["status"] == rounds[1][k]["status"] != "error"
        for k in rounds[0]
    )
    return dict(
        reports=rounds,
        projects=sorted(needed),
        repeated=repeated,
        calls=sum(len(x["ledger"]) for batch_ in logs for x in batch_.values()),
    )
