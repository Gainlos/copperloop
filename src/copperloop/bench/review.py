"""Re-execute the public conversation and numerical rules from the sealed input."""

from ..blind.workorder import canonical, digest
from ..intake.cohort import sha
from ..lineage import gateway
from ..multiplex import planner, validation
from ..transferlab.contract import need
from . import experiment, operator, session

POLICY = "0281a9e645d774e91a641bd3dfc523c61dff2d14503497e629e3634212402b90"


def pinned(folder):
    validation.pinned(folder.parent / "v58")
    need(experiment.lock(folder) == POLICY, "experiment_policy")
    return POLICY


def same(actual, wanted):
    need(canonical(actual) == canonical(wanted), "replay")


def client(key):
    name, mode = key.split("/")
    desk = session.Desk(name)
    queries = []
    tests = []

    def ask(tool, args):
        answer = desk.call(tool, args)
        queries.append(
            dict(
                name=tool,
                args=args,
                response=digest(canonical(answer)),
                size=len(gateway.wire(answer)),
            )
        )
        if "test" in answer:
            tests.append(answer["test"])
        return answer

    answer = operator.solve(ask, mode, planner)
    return desk, queries, tests, answer


def replay(key, record):
    _, mode = key.split("/")
    trace = record["trace"]
    need(trace["closed"] is True, "cleanup")
    if "issue" in record:
        need(bool(record["issue"]) and "submission" not in record, "guest_failure")
        return dict(status="runtime_error")
    desk, queries, tests, expected = client(key)
    env = dict(
        empty=True,
        modules=sorted(experiment.bundle(mode)),
        uid=65532,
        package=False,
        project=False,
        readable=[],
    )
    same(record["environment"], env)
    same(record["queries"], queries)
    same(record["submission"], expected)
    same(record["history"], desk.history)
    n = len(queries)
    sent = trace["sent"]
    received = trace["received"]
    need(
        trace["exit"] == 0
        and trace["phase"] == "done"
        and 0 < n == desk.calls == trace["attempts"] == trace["returned"] <= session.MAX_CALLS
        and len(sent) == n + 3
        and len(received) == n + 5
        and all(type(v) is int and 0 < v <= gateway.CAP for v in sent + received)
        and record["packets"] == [sent[1], 0, *sent[2:]]
        and sent[0] == len(gateway.wire(dict(mode="mcp")))
        and received[0] == len(gateway.wire(dict(environment=env)))
        and received[-1] == len(gateway.wire(dict(submission=expected))),
        "trace",
    )
    for number, q in enumerate(queries, 3):
        packet = dict(
            jsonrpc="2.0",
            id=number,
            method="tools/call",
            params=dict(name=q["name"], arguments=q["args"]),
        )
        need(len(gateway.wire(packet)) == received[number + 1], "tool_packet")
    work = expected["work"]
    need(
        type(work) is int
        and 0 <= work <= experiment.CAP
        and len(tests) == desk.tests <= session.MAX_TESTS
        and desk.edits <= session.MAX_EDITS,
        "budget",
    )
    first = desk.brief["proposal"]
    fields = [k for k in first if canonical(first[k]) != canonical(desk.design[k])]
    need(bool(fields) == bool(desk.edits), "edit_scope")
    return dict(
        status=desk.outcome["action"],
        calls=n,
        search=work,
        tests=desk.tests,
        corners=sum(t["reading"]["corners"] for t in tests),
        decision=expected["decision"],
        trigger=expected["trigger"],
        changed=fields,
        predicted_failure=any(desk.outcome["warnings"].values()),
        approvals=int(desk.outcome["approved"]),
        head=desk.head,
    )


def inspect(folder, data):
    need(data.keys() == {"inputs", "decisions", "links", "grades"}, "fields")
    meta = data["inputs"]
    need(
        meta["policy"] == pinned(folder)
        and meta["cases"] == experiment.roster()
        and meta["guest"] != meta["image"]
        and all(k.startswith("sha256:") and sha(k[7:]) for k in (meta["image"], meta["guest"])),
        "batch",
    )
    need(data["decisions"].keys() == set(meta["cases"]), "coverage")
    output = {k: replay(k, r) for k, r in data["decisions"].items()}
    links, jobs = experiment.queue(data["decisions"])
    same(links, data["links"])
    need(jobs.keys() == data["grades"].keys(), "missing_native")
    for identity, (job, files) in jobs.items():
        validation.inspect_grade(job, files, data["grades"][identity])
    return output
