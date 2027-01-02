"""Compare guest calls, measured decisions, project files and native pinouts."""

from collections import Counter

from ..docking.contract import pin
from ..lineage import gateway
from ..netboard import recover
from ..netsearch import instrument, participant
from ..netsearch import inventory as inv
from ..revision import core
from ..transferlab.contract import need
from . import campaign as c


def capture(spec, folders, assembly):
    names = {f"{i}-{a}" for i, a in c.jobs()}
    need(len(folders) == 2, "pair")
    groups = []
    for reverse, folder in enumerate(folders):
        need(not folder.is_symlink() and {p.name for p in folder.iterdir()} == names, "population")
        group = {}
        for k in sorted(names):
            root = folder / k
            need(not root.is_symlink(), "path")
            rec = core._read_record(root / "trial.json")
            item = rec["delivery"]
            need(rec["policy"] == pin(spec) and rec["reverse"] is bool(reverse), "batch")
            expected = {"trial.json"}
            if item:
                expected.add("project")
                files = core._read_snapshot(root / "project", item["files"])
                observed = recover.inspect(files, *assembly)
                need(pin(observed) == pin(item), "handoff")
            if not rec["error"]:
                need({p.name for p in root.iterdir()} == expected, "unexpected files")
            group[k] = rec
        groups.append(group)
    return groups


def exchange(rec, index, arm, prior):
    channel = rec["transport"]
    logs = rec["ledger"]
    need(
        type(rec["elapsed_ms"]) is int and rec["elapsed_ms"] >= 0 and len(logs) <= inv.BUDGET + 2,
        "duration",
    )
    host = instrument.Service(index)
    decision = participant.act(host.ask, arm)
    need(pin(logs) == pin(host.ledger[: len(logs)]), "requests")
    if "issue" in channel:
        need(rec["delivery"] is None and rec["error"] is None, "fault")
        return "timeout" if channel["issue"] == "timeout" else "runtime_error"
    need(
        pin(host.ledger) == pin(logs) == prior["trace"]
        and decision == channel["submission"] == prior["answer"],
        "decision",
    )
    need(
        channel["environment"]
        == dict(
            empty=True,
            modules=sorted(c.bundle(arm)),
            package=False,
            project=False,
            readable=[],
            uid=65532,
        ),
        "sandbox",
    )
    trace = channel["trace"]
    packets = channel["packets"]
    need(trace["closed"] is True and trace["phase"] == "done" and trace["exit"] == 0, "completion")
    need(
        len(packets) == len(logs) + 3
        and packets[1] == 0
        and packets.count(0) == 1
        and trace["attempts"] == trace["returned"] == len(logs)
        and len(trace["received"]) == len(logs) + 5
        and trace["sent"] == [len(gateway.wire(dict(mode="mcp"))), *[n for n in packets if n]]
        and trace["received"][0] == len(gateway.wire(dict(environment=channel["environment"])))
        and trace["received"][-1] == len(gateway.wire(dict(submission=decision)))
        and all(type(n) is int and 0 < n <= gateway.CAP for n in trace["received"] + trace["sent"]),
        "frames",
    )
    expected = [
        dict(
            name=v["name"],
            args=v["args"],
            response=pin(v["reply"]),
            size=len(gateway.wire(v["reply"])),
        )
        for v in logs
    ]
    need(pin(expected) == pin(channel["queries"]), "wire")
    if rec["error"]:
        need(not rec["delivery"] and "design" in decision, "write")
        return "project_error"
    item = rec["delivery"]
    if "review" in decision:
        need(not item, "review artifact")
        return "review"
    need(
        item
        and pin([item["topology"], item["design"]])
        == pin([decision["topology"], decision["design"]]),
        "circuit",
    )
    marks, witnesses = recover.nodes.summarize(item["design"], item["topology"])
    need(
        marks == item["margins"]
        and witnesses == item["points"]
        and item["pinout"] == recover.pinout(item["topology"])
        and item["changed"] == recover.changed_nets(item["topology"]),
        "readback",
    )
    return "pass" if min(marks) >= 0 else "escape"


def receipts(folder):
    need(not folder.is_symlink(), "link")
    files = list(folder.iterdir())
    need(all(p.suffix == ".json" and not p.is_symlink() for p in files), "receipt")
    return {p.stem: core._read_record(p) for p in files}


def grade(spec, groups, native, prior):
    need(len(groups) == 2, "groups")
    results = []
    seen = set()
    calls = 0
    signatures = []
    for reverse, group in enumerate(groups):
        need(set(group) == {f"{i}-{arm}" for i, arm in c.jobs()}, "trials")
        outcomes = {arm: Counter() for arm in inv.ARMS}
        keys = {}
        for i, arm in c.jobs():
            name = f"{i}-{arm}"
            record = group[name]
            need(record["policy"] == pin(spec) and record["reverse"] is bool(reverse), "reverse")
            outcome = exchange(record, i, arm, prior[str(i)][arm])
            outcomes[arm][outcome] += 1
            calls += len(record["ledger"])
            selection = record["delivery"]
            if selection:
                key = pin(selection["files"])
                need(
                    key in native and native[key]["files"] == selection["files"], "native evidence"
                )
                recover.native(native[key]["reports"], selection["pinout"])
                seen.add(key)
            keys[name] = pin([outcome, record["ledger"], selection])
        signatures.append(keys)
        results.append({k: dict(v) for k, v in outcomes.items()})
    need(seen == set(native), "unassigned")
    return dict(
        batches=results,
        calls=calls,
        projects=len(seen),
        matched=sum(signatures[0][k] == v for k, v in signatures[1].items()),
        signatures=list(map(pin, signatures)),
    )
