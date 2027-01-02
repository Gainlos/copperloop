"""Reconcile recorded physical checks with an independent replay and in-scope behavior."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..intake import cohort
from ..pool import runner, study
from ..suite.pack import require
from . import catalogue, electrical, experiment, physical, project

ARCHIVE = ("protocol.json", "measurements.json", "repeat.json", "summary.json")
UP = experiment.UPSTREAM


def reference(folder):
    origin = folder.parent / "v39"
    runner.pinned(origin)
    require(digest((origin / "results.lock").read_bytes()) == runner.RESULTS, "intake_results")
    report = study.verify(origin)
    record = next(r for r in report["records"] if r["id"] == project.ID)
    require(record["split"] == "dev" and record["status"] == "structural", "development_required")
    observed = next(
        r
        for r in parse((origin / "measurements-1.json").read_bytes())["rows"]
        if r["id"] == project.ID
    )
    row, material = next(pair for pair in study.roster(origin) if pair[0]["id"] == project.ID)
    require(row["commit"] == project.COMMIT and row["repo"] == project.UPSTREAM, "upstream_commit")
    checks = {f["path"]: f["sha256"] for f in material["files"]}
    return row, observed, checks


def validate_receipt(table, receipt, key, row, checks):
    source = digest(canonical(checks))
    if key == UP:
        require(receipt == dict(submitted=source, value=project.BASE), "upstream")
        return
    item = table[key]
    value = item["value"]
    bom = digest(project.order(item))
    changed = [] if value == project.BASE else sorted([row["pcb"], row["schematic"]])
    require(
        receipt
        == dict(
            source=source,
            submitted=receipt["submitted"],
            part=key,
            value=value,
            changed=changed,
            bom=bom,
        )
        and cohort.sha(receipt["submitted"]),
        "delivery_binding",
    )
    if not changed:
        require(
            receipt["submitted"] == digest(canonical(checks | {project.BOM: bom})),
            "unchanged_design",
        )


def inspect(folder, data):
    roster = catalogue.items(folder)
    row, published, checks = reference(folder)
    image = data["image"]
    require(
        image.startswith("sha256:")
        and cohort.sha(image[7:])
        and data["policy"] == experiment.lock(folder),
        "execution_lock",
    )
    require(
        data.keys() == {"policy", "image", "controls", "runs", "simulation"}
        and set(data["runs"]) == {UP, *roster},
        "roster",
    )
    controls = data["controls"]
    require(
        set(controls) == set(experiment.CONTROL)
        and all(cohort.sha(control["submitted"]) for control in controls.values()),
        "control_roster",
    )
    require(len({v["submitted"] for v in controls.values()}) == len(controls), "duplicate_controls")
    baseline = data["runs"][UP]["cad"]
    values = {}
    rows = {}
    identities = set()
    for key, job in data["runs"].items():
        receipt, actual = job["receipt"], job["cad"]
        validate_receipt(roster, receipt, key, row, checks)
        require(receipt["submitted"] not in identities, "duplicate_submission")
        identities.add(receipt["submitted"])
        value = receipt["value"]
        if "issue" in actual or "issue" in baseline:
            rows[key] = dict(value=value, status="unresolved", passed=None, issue="cad")
            continue
        physical.check(actual, baseline, published, value)
        sample = dict(
            id=project.ID,
            issue=None,
            structure=actual["structure"],
            violations=actual["violations"],
            saved_sha256=actual["saved"],
        )
        cohort.validate(row, sample)
        require((actual["saved"] == baseline["saved"]) == (value == project.BASE), "value_drift")
        require(values.setdefault(value, actual) == actual, "inconsistent_cad_reuse")
        rows[key] = dict(value=value)
    require(set(data["simulation"]) == values.keys(), "measurement_scope")
    tested = {}
    for value, sim in data["simulation"].items():
        if "issue" in sim:
            tested[value] = dict(status="unresolved", passed=None, issue=sim["issue"])
            continue
        uf = float(value[:-1])
        result = electrical.audit_spice(uf, sim)
        tested[value] = {k: result[k] for k in ("passed", "status", "ranges", "gates", "errors")}
        tested[value]["measured"] = len(result["measurements"])
        tested[value]["largest_disagreement"] = result.get("max_abs_error")
    return rows, tested


def compare(folder, first, second):
    require(first["image"] == second["image"], "different_images")
    cases, a = inspect(folder, first)
    _, b = inspect(folder, second)
    roster = catalogue.items(folder)
    result = {}
    stable_base = first["runs"][UP] == second["runs"][UP]
    for key, case in cases.items():
        value = case["value"]
        repeated = (
            stable_base
            and first["runs"][key] == second["runs"][key]
            and first["simulation"].get(value) == second["simulation"].get(value)
        )
        reading = a.get(value)
        if not repeated or not reading or reading != b.get(value) or "issue" in case:
            result[key] = dict(value=value, status="unresolved", passed=None, repeat=repeated)
        else:
            result[key] = dict(
                value=value, status=reading["status"], passed=reading["passed"], repeat=True
            )
        if key != UP:
            result[key].update(
                lifecycle=roster[key]["lifecycle"],
                distributor=roster[key]["distributor"],
                procurement_verified=False,
            )
    negative = {
        k: first["controls"][k] == second["controls"][k] and first["controls"][k]["reason"] == v
        for k, v in experiment.CONTROL.items()
    }
    passed = [k for k in roster if result[k]["passed"] is True]
    qualified = (
        result[UP]["status"] == "electrical_failure"
        and bool(passed)
        and all(negative.values())
        and all(v["passed"] is not None for v in result.values())
    )
    return dict(
        scope="one_development_branch",
        qualifies_as_control=qualified,
        cases=result,
        by_value=a,
        negative=negative,
        totals=dict(
            projects=1,
            ordered_parts=len(roster),
            passing_parts=len(passed),
            distinct_values=len({v["value"] for v in roster.values()}),
            passing_values=len({result[k]["value"] for k in passed}),
            measured_corners_per_pass=[
                sum(v.get("measured", 0) for v in test.values()) for test in (a, b)
            ],
            part_status=dict(Counter(result[k]["status"] for k in roster)),
            new_model_trials=0,
            procurement_approvals=0,
        ),
    )


def load(folder):
    raw = {name: (folder / name).read_bytes() for name in ARCHIVE}
    require(
        (folder / "results.lock").read_bytes() == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_bytes",
    )
    data = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    require(canonical(data) == raw["summary.json"], "aggregate_drift")
    return data
