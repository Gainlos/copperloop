"""Public audit of session commitments, measured gates and paired denominators."""

from itertools import combinations
from pathlib import Path

from ..blind import baselines, kit
from ..blind.workorder import DEV, canonical, digest, parse
from . import driver, protocol, stats, verify


def require(ok, code):
    if not ok:
        raise ValueError(code)


def native_status(native):
    if native["status"] == "runtime_error":
        require(
            native["quality"] is None
            and native["gates"].get("behavior") is None
            and native["observations"] == native["outside"] == 0,
            "runtime_measurement",
        )
        if not native["gates"]:
            return "runtime_error"
    if native["status"] == "invalid_artifact" and not native["gates"]:
        return "invalid_artifact"
    gates = native["gates"]
    require(
        set(gates)
        == {
            "erc",
            "drc",
            "parity",
            "agreement",
            "geometry",
            "mechanical",
            "topology",
            "procurement",
        }
        | (set() if native["status"] == "runtime_error" else {"behavior"}),
        "native_gates",
    )
    require(all(type(v) is bool for k, v in gates.items() if k != "behavior"), "native_flags")
    require(
        native["engines"] == {"kicad": "10.0.8", "ngspice": "44.2"} and native["saved"],
        "native_engines",
    )
    physical = native["physical_counts"]
    require(
        gates["drc"] == (not physical["drc"] and physical["opens"] == 0)
        and gates["erc"] == (not physical["erc"])
        and gates["parity"] == (not physical["parity"]),
        "physical_reports",
    )
    if native["status"] == "runtime_error":
        require(all(v for k, v in gates.items() if k != "procurement"), "runtime_physical")
        return "runtime_error"
    if not all(v for k, v in gates.items() if k not in {"behavior", "procurement"}):
        require(
            gates["behavior"] is None
            and native["observations"] == native["outside"] == 0
            and native["quality"]["worst_margin"] is None,
            "unmeasured_behavior",
        )
        return "physical_failure"
    require(
        native["observations"] > 0
        and 0 <= native["outside"] <= native["observations"]
        and gates["behavior"] is (native["outside"] == 0)
        and gates["behavior"] == (native["quality"]["worst_margin"] >= 0),
        "measured_behavior",
    )
    return (
        "procurement_failure"
        if not gates["procurement"]
        else "pass"
        if gates["behavior"]
        else "electrical_failure"
    )


def audit(data, plan, registration):
    rows = data["trials"]
    require(
        data["protocol"] == protocol.PROTOCOL
        and data["models"] == plan["models"]
        and data["registration"] == digest(canonical(registration)),
        "study_identity",
    )
    require(len(rows) == len(plan["order"]), "trial_count")
    closure = {}
    configs = {c["model"]: c for c in plan["models"]}
    for i, (row, slot) in enumerate(zip(rows, plan["order"], strict=True)):
        require(
            all(row[k] == v for k, v in slot.items())
            and row["config"] == configs.get(slot["arm"])
            and row["kit"] == plan["products"][slot["product"]],
            "slot_identity",
        )
        verify.validate_events(row)
        unrun = driver.stopped(
            [r | {"status": r["participant"]} for r in rows[: i - i % 2]], row["arm"]
        )
        require(
            bool(unrun) == (row["participant"] == "unrun")
            and (not unrun or row["reason"] == unrun),
            "stop_policy",
        )
        if row["participant"] == "delivered":
            require(
                set(row["submitted"]) == set(kit.FILES)
                and row["native"] is not None
                and row["status"] == native_status(row["native"]),
                "verdict",
            )
        else:
            require(
                row["native"] is None
                and row["participant"] == row["status"]
                and row["status"]
                in {"unrun", "invalid_submission", "runtime_error", "budget_exhausted"},
                "failure_type",
            )
        original = {k: v for k, v in row.items() if k not in ("native", "participant")}
        original["status"] = row["participant"]
        closure[row["id"]] = digest(canonical(original))
    require(digest(canonical(closure)) == data["closure"], "session_hash")
    require(data["groups"] == stats.summarize(rows), "statistics")
    return data


def pairs(rows):
    matched = {(r["arm"], r["product"], r["repeat"]): r for r in rows if r["status"] != "unrun"}
    for product in sorted({r["product"] for r in rows}):
        for left, right in combinations((*protocol.MODELS, *protocol.BASELINES), 2):
            deltas = []
            for k in (1, 2, 3):
                x, y = matched.get((left, product, k)), matched.get((right, product, k))
                if x and y:
                    deltas.append(int(x["status"] == "pass") - int(y["status"] == "pass"))
            yield dict(
                product=product,
                left=left,
                right=right,
                n=len(deltas),
                wins=deltas.count(1),
                ties=deltas.count(0),
                losses=deltas.count(-1),
                delta=sum(deltas) / 3 if len(deltas) == 3 else None,
            )


def receipt_cost(rows):
    events = [e for r in rows for e in r["events"]]
    return dict(
        requests=len(events),
        input_tokens=sum(e["tokens"][0] for e in events if e["tokens"]),
        output_tokens=sum(e["tokens"][1] for e in events if e["tokens"]),
        unreported=sum(e["tokens"] is None for e in events),
    )


def overview(data):
    rows = [r for r in data["trials"] if r["arm"] in protocol.MODELS]
    return dict(
        planned=len(rows),
        observed=sum(r["status"] != "unrun" for r in rows),
        passed=sum(r["status"] == "pass" for r in rows),
        submitted=sum(r["participant"] == "delivered" for r in rows),
        native_rejected=sum(
            r["native"] is not None and r["status"] not in {"pass", "runtime_error"} for r in rows
        ),
        native_errors=sum(r["native"] is not None and r["status"] == "runtime_error" for r in rows),
        participant_errors=sum(r["participant"] == "runtime_error" for r in rows),
        budget_exhausted=sum(r["status"] == "budget_exhausted" for r in rows),
        invalid_submissions=sum(r["status"] == "invalid_submission" for r in rows),
        **receipt_cost(rows),
    )


def check_probe(archive, cfg, preflight):
    # Validate the exact T00 bytes seen on the original CPU. Re-solving the preview
    # on a different BLAS build can change the final bit of a magnitude.
    record = parse((archive / "t00-preview.json").read_bytes())
    fixture = baselines.choose(DEV, "fixed")
    require(record["design"] == fixture and record["action"] == "preview_design", "fixture")
    feedback = digest(canonical(record["result"]))
    require(preflight["passed"] is True and len(preflight["trials"]) == 4, "admission")
    for config, row in zip(cfg["models"], preflight["trials"], strict=True):
        events = row["events"]
        require(
            all(row[k] == v for k, v in config.items())
            and row["status"] == "delivered"
            and [e["action"] for e in events] == ["preview_design", "submit_design"]
            and all(
                e["http"] == 200
                and e["stop"] == "tool_use"
                and e["design_sha256"] == digest(canonical(fixture))
                and e["tokens"]
                and e["tokens"][1] <= e["limit"]
                for e in events
            )
            and events[0]["feedback_sha256"] == feedback,
            "admission",
        )


def calibration(archive, cfg, preflight):
    check_probe(archive, cfg, preflight)
    rows = []
    for index in (1, 2):
        folder = archive / f"preflight-{index}"
        raw = (folder / "plan.json").read_bytes()
        old = parse(raw)
        receipt = parse((folder / "receipt.json").read_bytes())
        require(
            receipt["passed"] is False
            and receipt["plan"] == digest(raw)
            and all(
                old[k] == cfg[k]
                for k in ("models", "products", "tools", "order", "budget", "stops", "repeats")
            )
            and [r["model"] for r in receipt["trials"]] == list(protocol.MODELS),
            "probe_history",
        )
        rows.extend(receipt["trials"])
    return receipt_cost(rows + preflight["trials"])


def load(archive, lock):
    protocol.ensure(archive / "plan.json", lock)
    cfg = parse((archive / "plan.json").read_bytes())
    registration = parse((archive / "registration.json").read_bytes())
    preflight = parse((archive / "admission.json").read_bytes())
    require(
        registration == driver.runner_lock(archive / "plan.json", preflight)
        and preflight["plan"] == registration["plan_sha256"],
        "registration",
    )
    calibration(archive, cfg, preflight)
    raw = (archive / "summary.json").read_bytes()
    require(digest(raw) == (archive / "results.lock").read_text().strip(), "archive_digest")
    data = audit(parse(raw), cfg, registration)
    replay = parse((archive / "replay.json").read_bytes())
    native_errors = [r for r in data["trials"] if r["native"] and r["status"] == "runtime_error"]
    require(
        replay["summary"] == digest(raw)
        and replay["native_runs"] == 2
        and [r["id"] for r in native_errors] == [e["id"] for e in replay["native_errors"]]
        and all(
            e["code"] == "ngspice_diagnostic"
            and "singular matrix" in e["indicators"]
            and bool(r["native"]["gates"])
            for r, e in zip(native_errors, replay["native_errors"], strict=True)
        ),
        "replay_receipt",
    )
    return data | {"replay": replay}


def render(data, out):
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    require(template.count("__DATA__") == 1, "report_template")
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x", encoding="utf8") as stream:
        stream.write(template.replace("__DATA__", canonical(data).decode().replace("<", "\\u003c")))
