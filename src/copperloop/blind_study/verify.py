"""Read-only session inputs. The native grader runs after enrollment closes."""

from ..blind import baselines
from ..blind.grade import grade
from ..blind.participant import preview
from ..blind.workorder import canonical, digest, parse
from . import driver, protocol, stats
from .admission import write


def validate_events(row):
    events = row["events"]
    if len(events) > protocol.BUDGET["requests"]:
        raise ValueError("request_limit")
    ti = to = 0
    previews = 0
    for i, e in enumerate(events):
        cap = min(
            protocol.BUDGET["output_tokens"] - to, protocol.BUDGET["reported_token_guard"] - ti - to
        )
        if e["limit"] != cap or cap <= 0:
            raise ValueError("request_budget")
        if e["tokens"] is not None:
            a, b = e["tokens"]
            if not all(type(n) is int and n >= 0 for n in (a, b)):
                raise ValueError("bad_usage")
            ti += a
            to += b
        if i < len(events) - 1 and (e["http"] != 200 or "feedback_sha256" not in e):
            raise ValueError("continued_after_failure")
        if "feedback_sha256" in e:
            if e["action"] != "preview_design":
                raise ValueError("unexpected_feedback")
            previews += 1
    measured = bool(events) and all(e["tokens"] is not None for e in events)
    if [row["input_tokens"], row["output_tokens"]] != ([ti, to] if measured else [None, None]):
        raise ValueError("usage_mismatch")
    if previews > protocol.BUDGET["previews"] or (row["previews"] or 0) != previews:
        raise ValueError("preview_count")
    if row["arm"] in protocol.BASELINES:
        if events:
            raise ValueError("baseline_provider_use")
    elif row.get("submitted") and (
        not measured
        or events[-1]["action"] != "submit_design"
        or events[-1]["design_sha256"] != row["submitted"]["design.json"]
        or len(events) != previews + 1
        or to > protocol.BUDGET["output_tokens"]
    ):
        raise ValueError("missing_submit")


def verify_trial(folder, task, row):
    validate_events(row)
    for i in range(row["previews"] or 0):
        data = parse((folder / f"preview-{i + 1}.json").read_bytes())
        e = row["events"][i]
        if (
            digest(canonical(data["design"])) != e["design_sha256"]
            or digest(canonical(data["result"])) != e["feedback_sha256"]
            or data["result"] != preview(task, data["design"])
        ):
            raise ValueError("preview_drift")
    if row["status"] == "delivered":
        if driver.files(folder / "delivery") != row["submitted"]:
            raise ValueError("changed_submission")
        if (
            row["arm"] in protocol.BASELINES
            and canonical(baselines.choose(task, row["arm"]))
            != (folder / "delivery/design.json").read_bytes()
        ):
            raise ValueError("baseline_drift")


def closed(root, tasks, cfg):
    closure = parse((root / "closed.json").read_bytes())
    if set(closure) != {item["id"] for item in cfg["order"]}:
        raise ValueError("session_count")
    models = {m["model"]: m for m in cfg["models"]}
    rows = []
    for index, item in enumerate(cfg["order"]):
        key = item["id"]
        folder = root / "sessions" / key
        row = parse((folder / "trial.json").read_bytes())
        manifest = dict(
            **item, kit=cfg["products"][item["product"]], config=models.get(item["arm"])
        )
        if closure[key] != digest(canonical(row)) or any(row[k] != v for k, v in manifest.items()):
            raise ValueError("closed_session_drift")
        stop = driver.stopped(rows[: index - index % 2], item["arm"])
        if (row["status"] == "unrun") != bool(stop) or (stop and row["reason"] != stop):
            raise ValueError("breaker_drift")
        verify_trial(folder, tasks[item["product"]], row)
        rows.append(row)
    return rows


def verdict(result):
    electrical = result.get("electrical") or {}
    probes = electrical.get("probes", [])
    gates = result.get("gates", {})
    return dict(
        status=result["status"],
        gates=gates,
        quality=result.get("quality"),
        engines=result.get("engines"),
        saved=result["artifacts"].get("submission.kicad_pcb"),
        observations=len(probes),
        outside=sum(p["margin"] < 0 for p in probes),
        physical_counts={
            k: result.get("physical", {}).get(k) for k in ("drc", "opens", "erc", "parity")
        },
    )


def score(root, lock, registration, out):
    tasks, cfg = driver.inputs(root, lock, registration)
    rows = closed(root, tasks, cfg)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    trials = []
    for row in rows:
        item = {**row, "participant": row["status"], "native": None}
        if row["status"] == "delivered":
            source = root / "sessions" / row["id"] / "delivery"
            record = grade(tasks[row["product"]], source, out / row["id"])
            if record.get("submitted") != row["submitted"] or record["kit"] != row["kit"]:
                raise ValueError("native_identity")
            item.update(status=record["status"], native=verdict(record))
        trials.append(item)
    report = dict(
        protocol=protocol.PROTOCOL,
        registration=digest(registration.read_bytes()),
        closure=digest((root / "closed.json").read_bytes()),
        models=cfg["models"],
        trials=trials,
        groups=stats.summarize(trials),
    )
    write(out / "summary.json", report)
    return report
