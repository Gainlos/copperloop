"""Rederive the outcomes of the public development exercise, without participant files."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..filterbench import audit as prior
from ..intake import cohort, screen
from ..suite.pack import require
from . import controls, electrical, package, schema, trial

ARCHIVE = ("protocol.json", "measurements.json", "repeat.json", "summary.json")
RESULTS = "f28c4fa8027e79d3475afa6fcbd559630db79109af55bb2f26ccf57fa2dfde71"
PROTOCOL = "3ed95bd50bf90948154467f19fd970cf4daab8f797df8a447d9947a933806f28"
INVALID = dict(
    unchanged="unchanged",
    scalar_only="delivery_files",
    bill="bom_disagreement",
    rules="protected_file",
    untracked="unaccounted_change",
)
FAILURES = dict(
    ripple="mon_ripple_mv_pp",
    slow="mon_t95_ms",
    nominal="mon_ripple_mv_pp",
    short_current="fault_current_ma",
    original_load="ctrl_gain",
)
LABEL = dict(
    lowpass="单级低通",
    divider="分压与滤波",
    unchanged="原件不变",
    scalar_only="只改旧电容",
    bill="清单错配",
    rules="改动工程设置",
    untracked="夹带旧板改动",
    open_circuit="输出断路",
    short_circuit="对地短路",
    ripple="纹波超限",
    slow="建立过慢",
    nominal="仅标称自检",
    short_current="短路电流过大",
    original_load="原功能退化",
    engine_outage="仿真器缺失",
    search="预算内搜索",
)


def pinned(folder):
    require(trial.lock(folder) == PROTOCOL, "unrecognized_protocol")
    return PROTOCOL


def designs(data):
    result = controls.drawings()
    return result | dict(engine_outage=result["lowpass"], search=data["solver"]["design"])


def physical(row, original, proposal, measured):
    old, new = measured["before"], measured["after"]
    require(cohort.sha(measured["libraries"]), "library_binding")
    for record in (old, new):
        cohort.validate(
            row,
            dict(
                id=row["id"],
                issue=None,
                structure=record["structure"],
                violations=record["violations"],
                saved_sha256=record["saved"],
            ),
        )
        count = sum(sum(group.values()) for group in record["violations"].values())
        require(
            set(record) == {"types", "violations", "saved", "structure"}
            and all(type(n) is int and n > 0 for n in record["types"].values())
            and sum(record["types"].values()) == count,
            "native_count",
        )
    require(
        old["structure"] == original["structure"]
        and not old["types"]
        and old["saved"] != new["saved"],
        "original_readback",
    )
    checks = dict(
        native=not new["types"],
        linked=not screen.blockers(new),
        original=True,
        count=new["structure"]["linked"] == old["structure"]["linked"] + len(proposal["parts"]),
        scope=True,
        wiring=True,
    )
    fields = {"before", "after", "libraries", "checks"}
    if all(checks.values()):
        fields.add("parts")
        parts = measured["parts"]
        schema.topology(parts)
        checks.update(
            components=parts == sorted(proposal["parts"], key=lambda item: item["ref"]),
            order=package.bom(parts) == package.bom(proposal["parts"]),
        )
    require(
        set(measured) == fields and canonical(measured["checks"]) == canonical(checks),
        "readback_evidence",
    )
    return all(checks.values())


def inspect(folder, data):
    row, original, files = prior.reference(folder.parent / "v41")
    source = digest(canonical(files))
    require(
        set(data) == {"policy", "image", "source", "cases", "submissions", "solver"}
        and data["source"] == source
        and data["image"].startswith("sha256:")
        and cohort.sha(data["image"][7:])
        and data["policy"] == pinned(folder),
        "extension_lock",
    )
    cases = data["cases"]
    hashes = data["submissions"]
    require(cases.keys() == hashes.keys() == trial.EXPECTED.keys(), "missing_cases")
    require(
        hashes["unchanged"] == source
        and hashes["lowpass"] == hashes["engine_outage"]
        and len(set(hashes.values())) == len(hashes) - 1,
        "submission_collisions",
    )
    choices = designs(data)
    stats = data["solver"]["stats"]
    steps = [stats[k] for k in ("resistors", "rc_pairs", "layout_trials")]
    require(
        all(type(v) is int and v >= 0 for v in steps)
        and sum(steps) == stats["used"] <= stats["budget"] == trial.BUDGET
        and stats["corners"] == 9,
        "search_budget",
    )
    if choices["search"]:
        require(
            stats["status"] == "proposed" and stats["wire"] == schema.validate(**choices["search"]),
            "search_receipt",
        )
    else:
        require(
            stats["status"] in {"budget_exhausted", "no_rc_pair", "missing_geometry", "no_free_row"}
            and hashes["search"] is None,
            "submission_absent",
        )
    common = None
    reviews = {}
    for key, case in cases.items():
        value = hashes[key]
        proposal = choices.get(key)
        require(case["submitted"] == value, "submission_identity")
        status = case["status"]
        if key == "search" and proposal is None:
            require(case == dict(status="no_submission", submitted=None), "absent_result")
            reviews[key] = dict(status=status)
            continue
        require(cohort.sha(value), "unbound_delivery")
        if key in INVALID:
            require(
                case == dict(status="invalid_delivery", issue=INVALID[key], submitted=value),
                "invalid_control",
            )
            reviews[key] = dict(status=status, issue=case["issue"])
            continue
        if set(case) == {"status", "issue", "submitted"}:
            require(
                status == "unresolved" and isinstance(case["issue"], str) and case["issue"],
                "worker_issue",
            )
            reviews[key] = dict(status=status, issue=case["issue"])
            continue
        receipt = dict(
            schema=package.FORMAT,
            source=source,
            submitted=value,
            plan=digest(canonical(proposal)),
            bom=digest(package.bom(proposal["parts"])),
            size=schema.validate(**proposal),
        )
        require(canonical(receipt) == canonical(case["receipt"]), "plan_binding")
        pcb = case["physical"]
        reference = (pcb["libraries"], pcb["before"])
        if common is None:
            common = reference
        require(reference == common, "inconsistent_original")
        ready = physical(row, original, proposal, pcb)
        require(
            set(case)
            == {"status", "submitted", "receipt", "physical"}
            | ({"electrical"} if ready else set()),
            "stage_boundary",
        )
        if not ready:
            require(status == "physical_failure", "physical_gate")
            reviews[key] = dict(status=status, types=pcb["after"]["types"])
            continue
        measured = electrical.audit(pcb["parts"], case["electrical"])
        require(measured["status"] == status, "electrical_gate")
        reviews[key] = dict(
            status=status,
            failed=measured["failed"],
            unresolved=measured["unresolved"],
            errors=measured["errors"],
            corners=len(measured["measurements"]),
        )
    return reviews


def matches(key, record, case):
    if record["status"] != trial.EXPECTED[key]:
        return False
    if key in {"open_circuit", "short_circuit"}:
        return ("unconnected_items" if key == "open_circuit" else "shorting_items") in record[
            "types"
        ]
    if key == "engine_outage":
        return record.get("errors") == {"engine": "ngspice_missing"} and not record["failed"]
    if key in FAILURES:
        if key == "nominal":
            rows = case["electrical"]["measurements"]
            if not all(rows[-1]["gates"].values()):
                return False
        return FAILURES[key] in record["failed"]
    return True


def compare(folder, a, b):
    first, second = inspect(folder, a), inspect(folder, b)
    compatible = all(a[k] == b[k] for k in ("policy", "source", "image", "solver"))
    results = {}
    for k, v in first.items():
        same = (
            compatible and v == second[k] and canonical(a["cases"][k]) == canonical(b["cases"][k])
        )
        results[k] = v if same else dict(status="unresolved", issue="replay_disagreement")
    identical = canonical(a) == canonical(b)
    checks = {k: matches(k, results[k], a["cases"][k]) for k, v in trial.EXPECTED.items() if v}
    return dict(
        identical=identical,
        calibrated=identical and all(checks.values()),
        controls=checks,
        cases=results,
        totals=dict(
            development_projects=1,
            model_trials=0,
            witnesses=sum(results[k]["status"] == "pass" for k in ("lowpass", "divider")),
            rejected=sum(
                r["status"] in {"invalid_delivery", "physical_failure", "electrical_failure"}
                for k, r in results.items()
                if k != "search"
            ),
            baseline=results["search"]["status"],
            budget=trial.BUDGET,
            used=a["solver"]["stats"]["used"],
            statuses=dict(Counter(r["status"] for r in results.values())),
        ),
    )


def load(folder):
    raw = {name: (folder / name).read_bytes() for name in ARCHIVE}
    lock = (folder / "results.lock").read_bytes()
    require(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in raw.items()}),
        "extension_archive",
    )
    a, b = (parse(raw[n]) for n in ARCHIVE[1:3])
    result = compare(folder, a, b)
    require(canonical(result) == raw["summary.json"], "extension_summary")
    return result, a


def rows(folder):
    summary, data = load(folder)
    require(summary["identical"], "disputed_measurements")
    proposals = designs(data)
    return [
        dict(
            name=key,
            label=LABEL[key],
            role="witness"
            if key in ("divider", "lowpass")
            else "solver"
            if key == "search"
            else "negative",
            design=proposals.get(key),
            record=data["cases"][key],
        )
        for key in trial.EXPECTED
    ]
