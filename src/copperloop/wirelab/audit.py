"""Re-run deterministic decision code over authenticated replies, without Docker or KiCad."""

import gzip
from collections import Counter
from pathlib import Path

from shapely import LineString

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..lineage import gateway, runtime
from ..revision import core
from ..rewire import archive, grade, order, permit
from ..transferlab.contract import need
from . import decision, participant, study, workbench

POLICY = "bf25a5121c51c86eb48740a8ae2070446988b92e67e6d100a9ffbd8e4499346d"
RESULTS = "4a5ab5035930f5a6df5820d4e5d0f9d79d2477e8e83c8a7e05a93244669f7708"


def pinned(folder):
    spec = core._read_record(folder / "protocol.json")
    need(
        pin(spec) == POLICY and spec["plan"] == digest((folder / "PLAN.md").read_bytes()), "policy"
    )
    need(spec["previous"] == archive.LOCK and spec["layer"] == runtime.LAYER, "lineage")
    need(spec["arms"] == list(study.ARMS) and pin(spec["tools"]) == pin(workbench.SCHEMAS), "tools")
    for key, expected in spec["code"].items():
        need(expected == digest((Path(__file__).parent / (key + ".py")).read_bytes()), "driver")
    for arm in study.ARMS:
        need(
            spec["modules"][arm] == {k: digest(v) for k, v in study.bundle(arm).items()},
            "participant",
        )
    return spec


def prior(folder):
    pinned(folder)
    return {entry["key"]: entry for entry in archive.load(folder.parent / "v78")["data"]["entries"]}


def _instrument(sample):
    cache = sample["solutions"]
    used = set()
    for data in sample["projects"].values():
        grade.model(data, cache)
        used.update(k for v in data["observations"] for k in v["keys"].values())
    need(used == cache.keys(), "unused")
    return sample["projects"]


def transport(arm, trial, calls, final):
    environment = dict(
        readable=[],
        project=False,
        package=False,
        empty=True,
        uid=65532,
        modules=sorted(study.bundle(arm)),
    )
    trace = trial["trace"]
    need(
        pin(trial["environment"]) == pin(environment)
        and trace["phase"] == "done"
        and trace["closed"] is True
        and trace["exit"] == 0,
        "isolation",
    )
    count = len(calls)
    need(pin(trial["submission"]) == pin(final) and pin(trial["queries"]) == pin(calls), "replay")
    packets = trial["packets"]
    need(1 <= count == trace["attempts"] == trace["returned"] <= gateway.LIMIT, "budget")
    need(
        len(packets) == count + 3
        and packets[1] == 0
        and packets.count(0) == 1
        and all(type(n) is int and 0 <= n <= gateway.CAP for n in packets),
        "frames",
    )
    need(
        trace["sent"] == [len(gateway.wire(dict(mode="mcp"))), *[n for n in packets if n]]
        and trace["received"][0] == len(gateway.wire(dict(environment=environment)))
        and trace["received"][-1] == len(gateway.wire(dict(submission=final)))
        and len(trace["received"]) == count + 5
        and all(type(n) is int and 0 < n <= gateway.CAP for n in trace["sent"] + trace["received"]),
        "wire",
    )


def replay(record, base, preview, examiner):
    item = order.ORDERS[record["key"]]
    arm = record["arm"]
    trace = record["transport"]
    ledger = record["ledger"]
    need(len(ledger) <= gateway.LIMIT, "call_cap")
    attempts = sum(t["name"] == "propose" for t in ledger)
    need(attempts <= order.LIMIT, "proposals")
    if "issue" in record:
        need(
            set(trace) == {"trace", "issue"}
            and "inspection" not in record
            and "delivery" not in record
            and trace["trace"]["phase"] != "done",
            "contradiction",
        )
        issue = record["issue"]
        need(issue == trace["issue"] and "inspection" not in record, "error_status")
        return dict(
            outcome="timeout" if issue == "timeout" else "runtime",
            correct=False,
            delivered=False,
            attempts=attempts,
            calls=len(ledger),
            issue=issue,
        )
    counter = 0
    tickets = {"original": base["start"]["sha"]}
    queries = []
    props = {}

    def ask(name, args):
        nonlocal counter
        need(len(queries) < len(ledger), "missing_query")
        r = ledger[len(queries)]
        need(r["name"] == name and pin(r["args"]) == pin(args), "request")
        reply = r["reply"]
        if name == "deliver":
            need(
                args["ticket"] in tickets
                and pin(reply) == pin(dict(action="deliver", ticket=args["ticket"])),
                "commit",
            )
        if name == "escalate":
            need(pin(reply) == pin(dict(action="review", evidence=args)), "reason")
        if name == "brief":
            need(pin(reply) == pin(workbench.brief(item)), "terms")
        if name == "measure":
            need(pin(reply) == pin(workbench.meter(preview[tickets["original"]])), "measured")
        if name == "propose":
            counter += 1
            if reply["status"] == "measured":
                ticket = reply["ticket"]
                matches = [
                    sha for sha in preview if pin(dict(position=counter, data=sha)) == ticket
                ]
                need(len(matches) == 1, "ticket")
                ref = matches[0]
                need(
                    pin(reply)
                    == pin(dict(status="measured", ticket=ticket, **workbench.meter(preview[ref]))),
                    "preview",
                )
                tickets[ticket] = ref
                props[ticket] = args
            else:
                need(reply["status"] == "invalid" and set(reply) == {"status", "issue"}, "error")
        queries.append(
            dict(name=name, args=args, response=pin(reply), size=len(gateway.wire(reply)))
        )
        return reply

    final = participant.act(ask, arm)
    need(len(queries) == len(ledger) and pin(final) == pin(record["decision"]), "decision")
    transport(arm, trace, queries, final)
    checked = record["inspection"]
    before, after = checked["start"], checked["after"]
    need(before == base["start"], "original")
    if final["action"] == "deliver":
        ticket = final["ticket"]
        ref = tickets[ticket]
        need(ref == record["delivery"] == after["sha"], "handoff")
        if ref in preview:
            need(pin(preview[ref]) == pin(examiner[ref]), "remeasure")
        if ticket in props:
            patch = props[ticket]
            path = permit.points(item, patch["side"], patch["path"])
            expect = dict(
                action="edit", **patch, nm=round(LineString(path).length * 1e6), bends=len(path) - 2
            )
            need(pin(after["delta"]) == pin(expect), "edit_receipt")
            need(all(after["delta"][k] == v for k, v in props[ticket].items()), "edit")
        else:
            need(after == before, "no_edit")
    else:
        need("delivery" not in record and after is None, "extra_delivery")
    for x in (before, after):
        if x is not None:
            need(x["measurement"] == grade.budget(item, examiner[x["sha"]]), "limits")
    result = decision.disposition(item, before, final, after, examiner)
    need(pin(result) == pin(checked["result"]), "final_score")
    return dict(**result, attempts=attempts, calls=len(queries))


def summarize(batch, baseline):
    need(batch["policy"] == POLICY and type(batch["reverse"]) is bool, "policy")
    previews = _instrument(batch["previews"])
    finals = _instrument(batch["examiner"])
    sessions = batch["sessions"]
    book = {k + "-" + a for k in order.ORDERS for a in study.ARMS}
    need(sessions.keys() == book, "coverage")
    protocols = {}
    rows = {}
    for name, record in sessions.items():
        key, arm = name.split("-")
        need(record["arm"] == arm and record["key"] == key, "identity")
        rows[name] = replay(record, baseline[key], previews, finals)
        for message in record["ledger"]:
            tool = message["name"]
            if tool in ("brief", "copper", "measure"):
                token = key, tool
                need(
                    protocols.setdefault(token, pin(message["reply"])) == pin(message["reply"]),
                    "unequal_input",
                )
    arms = {}
    for arm in study.ARMS:
        values = [rows[k + "-" + arm] for k in order.ORDERS]
        arms[arm] = dict(
            orders=len(values),
            correct=sum(v["correct"] for v in values),
            delivered=sum(v["delivered"] for v in values),
            outcomes=dict(Counter(v["outcome"] for v in values)),
            attempts=sum(v["attempts"] for v in values),
            retried=sum(v["attempts"] > 1 for v in values),
            calls=sum(v["calls"] for v in values),
            length_nm=sum(v.get("nm", 0) for v in values),
            bends=sum(v.get("bends", 0) for v in values),
        )
    return dict(arms=arms, trials=rows, unique_projects=len(finals), previews=len(previews))


def compare(trials, baseline):
    need([r["reverse"] for r in trials] == [False, True], "sequence")
    scores = [summarize(t, baseline) for t in trials]
    return dict(
        batches=scores,
        matched=pin(scores[0]) == pin(scores[1]),
        same_traces=pin(trials[0]["sessions"]) == pin(trials[1]["sessions"]),
    )


def load(folder):
    base = prior(folder)
    blob = (folder / "trials.json.gz").read_bytes()
    need(digest(blob) == RESULTS, "study")
    data = parse(gzip.decompress(blob))
    need(pin(data["summary"]) == pin(compare(data["batches"], base)), "results")
    return data


def read(folder):
    need(folder.is_dir() and not folder.is_symlink(), "batch")
    trial = core._read_record(folder / "trial.json")
    need(
        core._read_record(folder / "start.json") == dict(policy=POLICY, reverse=trial["reverse"]),
        "manifest",
    )
    need(core._read_record(folder / "previews.json") == trial["previews"], "previews")
    allowed = {"start.json", "trial.json", "previews.json"}
    need(
        trial["sessions"].keys() == {k + "-" + arm for k in order.ORDERS for arm in study.ARMS},
        "matrix",
    )
    for name, row in trial["sessions"].items():
        allowed.add(name + ".json")
        need(
            core._read_record(folder / (name + ".json"))
            == {k: v for k, v in row.items() if k != "inspection"},
            "entry",
        )
        if "inspection" in row:
            allowed.add(name + "-grade.json")
            need(core._read_record(folder / (name + "-grade.json")) == row["inspection"], "grade")
        if "delivery" in row:
            allowed.add(name)
            study.read(folder / name, row["delivery"])
    need({p.name for p in folder.iterdir()} == allowed, "contents")
    return trial
