"""One fresh observation per supplied draft and one independent proposal per policy."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import canonical, digest, parse
from ..engineering.review import fingerprint
from ..fieldwork import archive, queries, search, values, verification
from ..fieldwork import study as observation
from ..lineage import gateway, runtime
from ..revision import core
from ..transferlab import complete, controls, isolation, qualification
from ..transferlab.contract import JOBS, need
from . import participant

ARMS = ("report", "restart", "revise")
DRAFTS = ("alternate", "open", "masked")
FAULTS = ("timeout", "partial", "stale")
ANCHOR = "CTL01-cc/open"
SCHEMAS = {
    "draft": queries._schema(),
    "preflight": queries._schema(snapshot=dict(type="string", pattern="^[0-9a-f]{64}$")),
    **queries.SCHEMAS,
}


def bundle():
    return gateway.bundle(
        Path(participant.__file__).read_bytes(),
        search=Path(search.__file__).read_bytes(),
        values=Path(values.__file__).read_bytes(),
    )


def protocol(folder):
    return dict(
        schema="one-preflight-1",
        queries=verification.pinned(folder.parent / "v51"),
        results=archive.RESULTS,
        plan=digest((folder / "PLAN.md").read_bytes()),
        modules={
            m: digest(Path(__file__).with_name(m + ".py").read_bytes())
            for m in ("study", "precheck")
        },
        guest={m: digest(data) for m, data in bundle().items()},
        jobs=list(JOBS),
        arms=list(ARMS),
        drafts=list(DRAFTS),
        faults=list(FAULTS),
        anchor=ANCHOR,
        caps=dict(queries=32, frame=32768, pairs=289, layout=131072, proposals=1),
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need(raw == (folder / "protocol.json").read_bytes(), "preflight_policy")
    return digest(raw)


def drafts(folder):
    old = parse((folder.parent / "v47/measurements.json").read_bytes())["participants"]
    recent = parse((folder.parent / "v51/measurements.json").read_bytes())["decisions"]
    return {
        job + "/" + tag: recent[job + "/masked"]["submission"]["channels"]
        if tag == "masked"
        else controls.variant(job, tag, old[job]["channels"])
        for job in JOBS
        for tag in DRAFTS
    }


def roster():
    regular = [job + "/" + tag for job in JOBS for tag in DRAFTS]
    return {
        key + "/" + arm: (key if key in regular else ANCHOR, arm, None if key in regular else key)
        for key in [*regular, *FAULTS]
        for arm in ARMS
    }


def observation_for(report, fault):
    if fault is None:
        return report
    if fault == "stale":
        return dict(
            report, snapshot=("0" if report["snapshot"][0] != "0" else "1") + report["snapshot"][1:]
        )
    need(fault in ("partial", "timeout"), "injection")
    return dict(status=fault, snapshot=report["snapshot"])


class Session:
    def __init__(self, mode, channels, snapshot, report, service):
        self.draft = dict(mode=mode, channels=channels, snapshot=snapshot)
        self.report = report
        self.service = service
        self.calls = 0

    def ask(self, name, args):
        self.calls += 1
        need(self.calls <= 32, "query_budget")
        if self.calls == 1:
            need(name == "draft" and args == {}, "draft_first")
            return self.draft
        if self.calls == 2:
            need(
                name == "preflight" and args == {"snapshot": self.draft["snapshot"]},
                "bound_observation",
            )
            return self.report
        need(name in queries.SCHEMAS, "read_only")
        return self.service.ask(name, args)


async def decide(base, job, guest, mode, channels, record, fault=None):
    if record["status"] != "observed":
        return dict(issue="preflight_unavailable")
    service = queries.Service(job, base.snapshot[base.paths["pcb"]])
    host = Session(
        mode,
        channels,
        record["receipt"]["submitted"],
        observation_for(record["public"], fault),
        service,
    )
    outcome = await gateway.execute(guest, bundle(), public=gateway.Public(SCHEMAS, host.ask))
    return dict(outcome, service_calls=host.calls)


async def collect(bases, guest, plans, scans, out):
    data = {}
    for name, (key, mode, fault) in roster().items():
        job = key.split("/")[0]
        base = bases[job.split("-")[0]]
        row = await decide(base, job, guest, mode, plans[key], scans[key], fault)
        data[name] = row
        core._write_record(out / (name.replace("/", "-") + ".json"), row)
        print(name, row.get("issue") or row["submission"]["reason"], flush=True)
        if "trace" in row:
            need(row["trace"]["closed"], "cleanup_unconfirmed")
    return data


def scan(base, image, job, files):
    record = isolation.execute(
        "copperloop.revisionlab.precheck", image, base, files, job, "scan", 180
    )
    if record["status"] == "observed":
        need(record["receipt"] == complete.verify(base, job, files), "preflight_binding")
    return record


def deliveries(bases, plans, decisions):
    copies = {}
    linked = {}

    def add(name, key, channels):
        job = key.split("/")[0]
        base = bases[job.split("-")[0]]
        raw = complete.compile_files(base, job, channels)
        sha = fingerprint(raw)
        copies[sha] = (base, job, raw)
        linked[name] = sha

    for key, channels in plans.items():
        add(key, key, channels)
    for name, (key, _, _) in roster().items():
        channels = decisions[name].get("submission", {}).get("channels")
        if channels:
            try:
                add(name, key, channels)
            except ValueError:
                linked[name] = "invalid_delivery"
    return linked, copies


def run(folder, cache, image, guest, out):
    policy = lock(folder)
    core._fresh(out, (folder, cache))
    archive.load(folder.parent / "v51")
    bases = observation.source(folder, cache)
    plans = drafts(folder)
    image = isolation.resolve(image)
    guest = runtime.inspect(guest)
    inputs = dict(
        policy=policy,
        cases=list(roster()),
        image=image,
        guest=guest,
        sources={k: v.source() for k, v in bases.items()},
    )
    out.mkdir(parents=True)
    core._write_record(out / "inputs.json", inputs)

    def one(key):
        job = key.split("/")[0]
        base = bases[job.split("-")[0]]
        raw = complete.compile_files(base, job, plans[key])
        result = scan(base, image, job, raw)
        core._write_record(out / (key.replace("/", "-") + "-scan.json"), result)
        print(key, result.get("issue", result.get("public")), flush=True)
        return key, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        scans = dict(pool.map(one, plans))
    decisions = asyncio.run(collect(bases, guest, plans, scans, out))
    core._write_record(out / "decisions.json", decisions)
    links, copies = deliveries(bases, plans, decisions)
    core._write_record(out / "links.json", links)

    def grade(sha):
        base, job, raw = copies[sha]
        result = qualification.evaluate(base, job, image, raw)
        core._write_record(out / (sha + ".json"), result)
        print(sha[:12], result["status"], flush=True)
        return sha, result

    with ThreadPoolExecutor(max_workers=2) as pool:
        grades = dict(pool.map(grade, copies))
    need(
        policy == lock(folder)
        and inputs["sources"]
        == {k: v.source() for k, v in observation.source(folder, cache).items()},
        "input_drift",
    )
    data = dict(inputs=inputs, scans=scans, decisions=decisions, links=links, grades=grades)
    core._write_record(out / "measurements.json", data)
    return data
