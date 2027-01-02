"""Check the full roster and reconstruct every submitted file identity before grading."""

from ..blind.grade import grade
from ..blind.participant import preview
from ..blind.workorder import canonical, digest, parse
from ..blind_study import driver, verify
from ..blind_study.admission import write
from . import session, stats, study


def events(row):
    spent = generated = previews = 0
    calls = row["events"]
    if len(calls) > session.LIMITS["requests"]:
        raise ValueError("request_count")
    for i, e in enumerate(calls):
        limit = min(row["cap"] - generated, session.LIMITS["reported_token_guard"] - spent)
        if limit <= 0 or limit != e["limit"]:
            raise ValueError("budget")
        if e["tokens"] is not None:
            a, b = e["tokens"]
            if any(type(n) is not int or n < 0 for n in (a, b)):
                raise ValueError("invalid_tokens")
            spent += a + b
            generated += b
            if b > limit and (i + 1 < len(calls) or row["reason"] != "output_cap"):
                raise ValueError("over_cap")
        if "feedback_sha256" in e:
            if e["action"] != "preview_design" or e["http"] != 200 or not e["tokens"]:
                raise ValueError("unauthorized_feedback")
            previews += 1
        elif i + 1 < len(calls):
            raise ValueError("continued_after_stop")
    reported = bool(calls) and all(e["tokens"] for e in calls)
    if (row["input_tokens"], row["output_tokens"]) != (
        (spent - generated, generated) if reported else (None, None)
    ):
        raise ValueError("token_receipt")
    if previews > session.LIMITS["previews"] or previews != (row["previews"] or 0):
        raise ValueError("previews")
    if row["status"] == "delivered":
        if (
            not reported
            or calls[-1]["action"] != "submit_design"
            or calls[-1]["http"] != 200
            or calls[-1]["design_sha256"] != row["submitted"]["design.json"]
            or len(calls) != previews + 1
            or generated > row["cap"]
        ):
            raise ValueError("missing_submission")
    elif "submitted" in row or row["status"] not in {
        "runtime_error",
        "budget_exhausted",
        "invalid_submission",
        "unrun",
    }:
        raise ValueError("unknown_status")


def identities(rows, cfg):
    if len(rows) != len(cfg["order"]):
        raise ValueError("count")
    for slot, row in zip(cfg["order"], rows, strict=True):
        manifest = study.record(slot, cfg)
        if any(row[k] != v for k, v in manifest.items()):
            raise ValueError("slot")
        events(row)
    return {r["id"]: digest(canonical(r)) for r in rows}


def closed(root, cfg, tasks):
    rows = [parse((root / s["id"] / "trial.json").read_bytes()) for s in cfg["order"]]
    if (root / "plan.json").read_bytes() != canonical(cfg) or (
        root / "closed.json"
    ).read_bytes() != canonical(identities(rows, cfg)):
        raise ValueError("closure")
    for row in rows:
        path = root / row["id"]
        for i in range(row["previews"] or 0):
            saved = parse((path / f"preview-{i + 1}.json").read_bytes())
            event = row["events"][i]
            if (
                digest(canonical(saved["design"])) != event["design_sha256"]
                or digest(canonical(saved["result"])) != event["feedback_sha256"]
                or saved["result"] != preview(tasks[row["product"]], saved["design"])
            ):
                raise ValueError("preview_drift")
        if row["status"] == "delivered" and driver.files(path / "delivery") != row["submitted"]:
            raise ValueError("delivery_drift")
    return rows


def run(root, kits, lock, archive, out):
    cfg = study.frozen(lock, archive)
    tasks = study.inputs(kits, cfg)
    rows = closed(root, cfg, tasks)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    trials = []
    for row in rows:
        item = row | dict(native=None, participant=row["status"])
        if row["status"] == "delivered":
            record = grade(tasks[row["product"]], root / row["id"] / "delivery", out / row["id"])
            if record["kit"] != row["kit"] or record.get("submitted") != row["submitted"]:
                raise ValueError("grade_identity")
            item.update(status=record["status"], native=verify.verdict(record))
        trials.append(item)
    data = dict(
        protocol=study.PROTOCOL,
        models=cfg["models"],
        plan=digest(canonical(cfg)),
        closure=digest((root / "closed.json").read_bytes()),
        trials=trials,
        **stats.summarize(trials),
    )
    write(out / "summary.json", data)
    return data
