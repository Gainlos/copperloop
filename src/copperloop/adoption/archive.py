"""Reconstruct expected native records from the prior paired experiment."""

from copy import deepcopy

from ..blind.workorder import canonical, digest, parse
from ..intake.cohort import sha
from ..reprobe import archive as parent
from ..transferlab.contract import need
from . import study

POLICY = "e58e1026e39c8e32fac7f826c84f9a3e577fd047f854f0257a3f3c25efe9d691"
RESULTS = "637aa944d5ad0fb053bc13ced2a6717eb8fcda180a92faa24c12f02b0a466730"
ADOPT = ("timing", "resistors", "combined")
START_ERROR = ("cross_ticket", "other_channel")
STALE = {"wrong_receipt": "approval_mismatch", "later_program": "stale_review"}
DENIED = {
    "expire": "expired",
    "decline": "rejected",
    "infeasible": "blocked",
    "overedit": "blocked",
}


def pinned(folder):
    need(study.lock(folder) == POLICY, "adoption_policy")
    return POLICY


def reference(folder):
    raw = parent.retained(folder.parent / "v64")
    return parse(raw["summary.json"]), parse(raw["measurements.json"])


def native_subset(original, rows):
    selected = {}
    for row in rows:
        name, key = row["assembly"], row["flight"]
        base = original[name]
        if name not in selected:
            selected[name] = deepcopy(base)
            selected[name]["measurement"]["loads"] = {}
        selected[name]["measurement"]["loads"][key] = base["measurement"]["loads"][key]
    return selected


def expected(key, arm, ref, material):
    order = ref["orders"][key]
    before = ref["rows"][key]["keep"]
    candidate = ref["rows"][key][arm]
    builds = native_subset(material["assemblies"], [before, candidate])
    flight = ref["flights"]
    measurements = [flight[r["flight"]] for r in (before, candidate)]
    scope = builds[candidate["assembly"]]["change"]["scope"]
    target = ref["bounds"]["tasks"][key]["optimal"]
    cost = [candidate["parts"], candidate["clock_change"]]
    reasons = []
    if candidate["status"] != "pass":
        reasons.append("candidate_" + candidate["status"])
    if target is None:
        reasons.append("no_solution_in_grid")
    elif target != cost:
        reasons.append("unnecessary_change")
    return dict(
        order=key,
        job=order["job"],
        active=order["active"],
        policy=POLICY,
        image=material["image"],
        eligible=not reasons,
        issues=reasons,
        before=measurements[0],
        after=measurements[1],
        action=candidate["action"],
        cost=cost,
        minimum=target,
        scope=scope,
        start=order["initial"],
        proposed=candidate["schedule"],
        native=digest(canonical(builds)),
        boards=len(builds),
        fixtures=len({r["flight"] for r in (before, candidate)}),
    )


def reconstruct(name, hashes, ref, material):
    key, arm = study.CASES[name]
    before, after = hashes
    need(
        sha(before) and sha(after) and ((before == after) == (name == "retain")), "package_identity"
    )
    row = dict(order=key, arm=arm, original=before, candidate=after, phase="stage", native=[])
    if name in START_ERROR:
        return row | dict(issue="verification_failed", export_present=False)
    evidence = expected(key, arm, ref, material)
    eligible = evidence["eligible"]
    need(eligible == (name not in ("infeasible", "overedit")), "baseline")
    delta = dict(
        project_files=["project/" + item["path"] for item in evidence["scope"]["files"]],
        fixture_changed=name != "retain",
    )
    row.update(
        stage=dict(
            status="retained" if name == "retain" else "pending" if eligible else "blocked",
            evidence=evidence,
            changes=delta,
            blockers=[] if eligible else ["candidate_issues"],
        )
    )
    row["native"].append(evidence["native"])
    if name == "retain":
        return row
    row["phase"] = "decision"
    if name == "later_program":
        row["native"].append(expected(key, "keep", ref, material)["native"])
    elif name != "wrong_receipt":
        row["native"].append(evidence["native"])
    if name in STALE:
        return row | dict(issue=STALE[name], export_present=False)
    if name in ADOPT:
        return row | dict(
            phase="restore",
            decision=dict(status="adopted", selected="candidate", export_sha256=after),
            restore=dict(status="reverted", selected="original", export_sha256=before),
        )
    return row | dict(decision=dict(status=DENIED[name], selected="original", export_sha256=before))


def compare(folder, a, b):
    pinned(folder)
    ref, material = reference(folder)
    need(canonical(a) == canonical(b), "disputed_session")
    need(
        a.keys() == {"policy", "results", "image"}
        and a["policy"] == POLICY
        and a["image"] == material["image"]
        and a["results"].keys() == study.CASES.keys(),
        "scope",
    )
    rows = a["results"]
    origins = {}
    proposals = {}
    checks = boards = loads = 0
    for name, (key, arm) in study.CASES.items():
        actual = rows[name]
        original, candidate = actual["original"], actual["candidate"]
        need(
            origins.setdefault(key, original) == original
            and proposals.setdefault(original, key) == key,
            "bundle_swap",
        )
        if name not in START_ERROR:
            reference_key = (key, arm)
            need(proposals.setdefault(reference_key, candidate) == candidate, "candidate_swap")
            if name != "retain":
                need(
                    proposals.setdefault(candidate, reference_key) == reference_key,
                    "duplicate_candidate",
                )
        wanted = reconstruct(name, (original, candidate), ref, material)
        need(canonical(wanted) == canonical(actual), "unexpected_outcome_" + name)
        for i, event in enumerate(wanted["native"]):
            record = expected(
                key, "keep" if name == "later_program" and i == 1 else arm, ref, material
            )
            need(record["native"] == event, "recheck")
            checks += 1
            boards += record["boards"]
            loads += record["fixtures"]
    totals = dict(
        per_batch=True,
        batches=2,
        identical=True,
        cases=len(rows),
        retained=1,
        adopted=len(ADOPT),
        restored=len(ADOPT),
        rejected=1,
        expired=1,
        blocked=2,
        invalid_package=len(START_ERROR),
        stale_or_wrong_approval=len(STALE),
        inspections=checks,
        native_boards=boards,
        fixture_checks=loads,
        incorrect_adoptions=0,
        model_calls=0,
    )
    return dict(totals=totals, results=rows)


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    spec = (folder / "results.lock").read_bytes()
    need(
        digest(spec) == RESULTS and canonical({k: digest(v) for k, v in raw.items()}) == spec,
        "adoption_lock",
    )
    data = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(data) == raw["summary.json"], "adoption_totals")
    return data
