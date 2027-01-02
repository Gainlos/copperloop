"""Reference participant boundary. Geometry is supplied by the host only after the call."""

import asyncio
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..revision import core
from ..transferlab import archive, complete, originals, placement, selector
from ..transferlab.contract import GRID, JOBS, need
from . import gateway, runtime

SCHEMAS = {"brief": dict(type="object", properties={}, additionalProperties=False)}
KINDS = ("cc", "pull")
MODES = ("input", "mcp")


def files():
    return gateway.bundle(
        Path(__file__).with_name("reference.py").read_bytes(),
        selector=Path(selector.__file__).read_bytes(),
        contract=("GRID=" + repr(tuple(GRID)) + "\n").encode(),
    )


def source_digest():
    return {k: digest(v) for k, v in files().items()}


def protocol(folder):
    return dict(
        schema="isolated-values-1",
        base=archive.pinned(folder.parent / "v47"),
        archive=archive.RESULTS,
        layer=runtime.LAYER,
        guest_files=source_digest(),
        schemas=SCHEMAS,
        modules={
            k: digest(Path(__file__).with_name(k + ".py").read_bytes())
            for k in ("runtime", "gateway", "guest", "boundary")
        },
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


def lock(folder):
    spec = canonical(protocol(folder))
    need(spec == (folder / "protocol.json").read_bytes(), "boundary_policy")
    return digest(spec)


def ask(kind):
    def query(name, args):
        need(name == "brief" and args == {}, "fixture_only")
        return dict(kind=kind)

    return gateway.Public(SCHEMAS, query)


def assignment():
    for kind in KINDS:
        for mode in MODES:
            for positive in (False, True):
                yield kind, mode, positive


def label(kind, mode, positive):
    return f"{kind}-{mode}-" + ("probe" if positive else "isolated")


def delivery(folder, cache, decisions):
    # The guest receives neither the geometry nor this comparison.
    refs = originals.references(folder.parent)
    result = {}
    for job, nets in JOBS.items():
        code, kind = job.split("-")
        project = originals.load(refs, code, cache)
        geometry = placement.solve(project.snapshot[project.paths["pcb"]], list(nets))
        for mode in MODES:
            choice = decisions[label(kind, mode, False)]["submission"]
            cells = [
                dict(g, **values)
                for g, values in zip(geometry["channels"], choice["channels"], strict=True)
            ]
            raw = complete.compile_files(project, job, cells)
            result[job + "/" + mode] = complete.verify(project, job, raw)
    return result


async def measure(folder, cache, image, out):
    policy = lock(folder)
    core._fresh(out, (cache, folder))
    image = runtime.inspect(image)
    decisions = {}
    out.mkdir(parents=True)
    modules = files()
    core._write_record(
        out / "attempts.json",
        dict(policy=policy, image=image, cases=[label(*a) for a in assignment()]),
    )
    for kind, mode, positive in assignment():
        opts = dict(public=ask(kind)) if mode == "mcp" else dict(initial=dict(kind=kind))
        key = label(kind, mode, positive)
        record = await gateway.execute(image, modules, expose=positive, **opts)
        decisions[key] = record
        core._write_record(out / (key + ".json"), record)
        need(record["trace"]["closed"], "cleanup_unconfirmed")
    need(all("issue" not in v for v in decisions.values()), "incomplete_boundary")
    receipts = delivery(folder, cache, decisions)
    need(lock(folder) == policy and runtime.inspect(image) == image, "boundary_drift")
    return dict(policy=policy, image=image, decisions=decisions, deliveries=receipts)


def run(folder, cache, image, out):
    data = asyncio.run(measure(folder, cache, image, out))
    core._write_record(out / "measurements.json", data)
    return data


def summarize(folder, data):
    need(data["policy"] == lock(folder), "policy_binding")
    archive.load(folder.parent / "v47")
    outer = parse((folder.parent / "v47/measurements.json").read_bytes())
    expected = {label(*a) for a in assignment()}
    need(
        set(data) == {"policy", "image", "decisions", "deliveries"}
        and data["decisions"].keys() == expected,
        "decision_roster",
    )
    counts = []
    for kind, mode, positive in assignment():
        row = data["decisions"][label(kind, mode, positive)]
        expected_environment = dict(
            readable=list(gateway.LABELS) if positive else [],
            uid=65532,
            empty=True,
            modules=sorted(files()),
            package=False,
            project=False,
        )
        need(canonical(row["environment"]) == canonical(expected_environment), "boundary_exposure")
        need(
            set(row) == {"packets", "environment", "queries", "submission", "trace"}
            and canonical(row["submission"]) == canonical(selector.choose(kind, 289)),
            "guest_answer",
        )
        packets = row["packets"]
        brief = dict(kind=kind)
        observed = dict(
            name="brief", args={}, response=digest(canonical(brief)), size=len(gateway.wire(brief))
        )
        trace = row["trace"]
        via = mode == "mcp"
        need(
            trace["phase"] == "done"
            and trace["closed"] is True
            and trace["exit"] == 0
            and trace["attempts"] == trace["returned"] == int(via)
            and len(trace["sent"]) == (4 if via else 1)
            and len(trace["received"]) == (6 if via else 2)
            and all(
                type(n) is int and 0 < n <= gateway.CAP for n in trace["sent"] + trace["received"]
            )
            and trace["sent"][1:] == [n for n in packets if n]
            and trace["received"][0] == len(gateway.wire(dict(environment=expected_environment)))
            and trace["received"][-1] == len(gateway.wire(dict(submission=row["submission"]))),
            "transport_accounting",
        )
        if mode == "mcp":
            need(
                len(packets) == 4
                and packets[1] == 0
                and all(type(v) is int and 0 < v <= gateway.CAP for v in (packets[0], *packets[2:]))
                and row["queries"] == [observed],
                "mcp_exchange",
            )
            counts.extend(packets)
        else:
            need(not packets and not row["queries"], "unexpected_exchange")
    need(
        data["deliveries"].keys() == {job + "/" + mode for job in JOBS for mode in MODES},
        "receipt_roster",
    )
    for label_, receipt in data["deliveries"].items():
        evidence = outer["cases"][label_.split("/")[0] + "/participant"]
        need(
            evidence["status"] == "pass" and canonical(evidence["receipt"]) == canonical(receipt),
            "delivery_binding",
        )
    return dict(
        sessions=len(expected),
        isolated=4,
        marker_controls=4,
        markers_per_control=len(gateway.LABELS),
        exposed_in_isolation=0,
        guest_decisions=4,
        unique_fixtures=len(KINDS),
        orders=len(JOBS),
        projects=3,
        compiled=8,
        unique_submissions=len({v["submitted"] for v in data["deliveries"].values()}),
        mcp_max_bytes=max(counts),
        native_reexecutions=0,
        model_calls=0,
    )
