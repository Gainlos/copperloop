"""Export a paired monitor. Accept custom controller bytes inside the controlled template."""

from ..blind.workorder import canonical, parse
from ..engineering import review as files
from ..multiplex import limits
from ..revision import core
from ..transferlab import isolation
from ..transferlab.contract import need
from . import contract, participant, review, study


def validate(plan):
    need(type(plan) is dict and set(plan) == {"design", "sites", "firmware"}, "selection")
    limits.validate("balanced", plan["design"])
    sites = plan["sites"]
    need(
        type(sites) is list
        and len(sites) == 2
        and all(type(v) is int and v in range(1, 11) for v in sites),
        "sites",
    )
    raw = plan["firmware"]
    need(type(raw) is str and raw.isascii() and len(raw) <= 1024, "firmware")
    return plan


def make(plan):
    validate(plan)
    items = {v: study.emit(plan, v) for v in ("A", "B")}
    return {"monitor.json": canonical(dict(design=plan["design"], sites=plan["sites"]))} | {
        f"{v}/{k}": raw for v, item in items.items() for k, raw in item.items()
    }


def open_pair(root):
    content = files.files(root, limit=1048576)
    need("monitor.json" in content and "A/" + contract.ROM in content, "paired_monitor")
    data = parse(content["monitor.json"])
    need(type(data) is dict and data.keys() == {"design", "sites"}, "monitor_plan")
    raw = content["A/" + contract.ROM].decode("ascii")
    plan = validate(dict(data, firmware=raw))
    need(make(plan) == content, "assembly_drift")
    return plan, files.fingerprint(content)


def build(order, mode, out, custom=None):
    core._fresh(out, (custom,) if custom else ())
    if custom:
        need(mode == "joint", "choose_strategy_or_custom")
        need(
            not custom.is_symlink() and custom.is_file() and custom.stat().st_nlink == 1,
            "custom_file",
        )
        with custom.open("rb") as stream:
            raw = stream.read(8193)
        need(len(raw) <= 8192, "custom_limit")
        proposal = validate(parse(raw))
    else:
        proposal = participant.solve_input(study.question(order + "/" + mode))
        need(proposal["status"] == "proposed", "review_required")
        proposal = {n: proposal[n] for n in ("design", "sites", "firmware")}
    content = make(proposal)
    core._write_snapshot(out, content)
    return dict(
        order=order,
        fingerprint=files.fingerprint(content),
        fresh_native=0,
        controller=contract.read(proposal["firmware"].encode("ascii"), contract.ORDERS[order][1]),
    )


def check(order, root, image, out):
    core._fresh(out, (root,))
    plan, pin = open_pair(root)
    worker = isolation.resolve(image)
    out.mkdir(parents=True)
    info = dict(order=order, submitted=pin, image=worker)
    core._write_record(out / "input.json", info)
    status = {}
    for v in ("A", "B"):
        raw = study.emit(plan, v)
        job = order + "/" + v
        record = study.evaluate(job, raw, worker)
        core._write_record(out / (v + ".json"), record)
        review.grade(job, raw, record)
        status[v] = record["status"]
    need(open_pair(root) == (plan, pin), "input_changed")
    result = dict(
        info, assemblies=status, passed=all(s == "pass" for s in status.values()), fresh_native=2
    )
    core._write_record(out / "result.json", result)
    return result
