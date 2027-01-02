"""Single offline entry point. Each study retains its original trust assumptions."""

from ..adjudication import study as shadow
from ..anchoring import audit as anchor
from ..blind.workorder import canonical, digest, parse
from ..blind_study import report as initial
from ..budget_study import report as budgets
from ..concordance import audit as diagnostics
from ..concordance import recheck
from ..fieldwork import archive as field
from ..multiplex import archive as multiplex
from ..revisionlab import archive as repair
from ..secondread import audit as reader
from ..transferlab import archive as transfers
from ..transferlab.contract import need
from . import cohorts

PIN = "3869332717bbeaf1efdf8c2d0e82877819ab7ac4cbb18e72334dfd8ac6992551"
MODULES = {
    "v47": transfers,
    "v51": field,
    "v52": repair,
    "v53": reader,
    "v54": diagnostics,
    "v56": recheck,
    "v57": anchor,
    "v58": multiplex,
}
PUBLIC = ("external/first-three.json", "external/additional-seven.json")
INPUTS = (
    "v59/PLAN.md",
    "v33/lock.json",
    "v34/plan.json",
    "v35/plan.json",
    *(k + "/summary.json" for k in ("v34", "v35", "v36", *MODULES)),
    *PUBLIC,
)


def manifest(root):
    return {p: digest((root / p).read_bytes()) for p in INPUTS}


def external(files):
    seen = {}
    need(len(files) == 2, "external_batches")
    header = {k: v for k, v in files[0].items() if k != "results"}
    for frame, n in zip(files, (3, 7), strict=True):
        need(
            {k: v for k, v in frame.items() if k != "results"} == header
            and len(frame["results"]) == n,
            "external_context",
        )
        for d in frame["results"]:
            task = d["task"]
            need(task not in seen and len(d["runs"]) == 2, "external_identity")
            result = {}
            for record in d["runs"]:
                name = record["arm"]
                expected = {"noop": 0, "reference": 1}[name]
                value = record["reward"]
                need(
                    name not in result
                    and record["expected"] == expected
                    and (value is None or type(value) in (int, float) and 0 <= value <= 1)
                    and record["matched"] is (value == expected),
                    "external_reward",
                )
                result[name] = value
            seen[task] = dict(**result, calibrated=result["noop"] == 0 and result["reference"] == 1)
    rewards = [v[arm] for v in seen.values() for arm in ("noop", "reference")]
    return dict(
        context=header,
        tasks=seen,
        attempts=len(rewards),
        missing=rewards.count(None),
        partial=sum(z is not None and 0 < z < 1 for z in rewards),
        paired=sum(d["calibrated"] for d in seen.values()),
        empty_zero=sum(d["noop"] == 0 for d in seen.values()),
        reference_full=sum(d["reference"] == 1 for d in seen.values()),
    )


def reconstruct(root):
    records = manifest(root)
    lock = root / "v33/lock.json"
    old = initial.load(root / "v34", lock)
    batch = budgets.load(lock, root / "v35")
    reviewed = shadow.check(root / "v36")
    model = cohorts.reduce(old, batch, reviewed)
    reports = {k: module.load(root / k) for k, module in MODULES.items()}
    dev = {k: v["totals"] for k, v in reports.items()}
    for stats in dev.values():
        need(
            stats["model_calls"] == 0
            and stats.get("holdouts", stats.get("products_held_out")) == 0,
            "dev_only",
        )
    outside = external([parse((root / p).read_bytes()) for p in PUBLIC])
    need(manifest(root) == records, "inputs_changed")
    return dict(
        schema="copperloop-evidence-1",
        inputs=records,
        experiments=model,
        development=dev,
        public_calibration=outside,
    )


def load(root):
    raw = (root / "v59/index.json").read_bytes()
    need(digest(raw) == PIN, "index_lock")
    need(parse(raw)["inputs"] == manifest(root), "changed_source")
    record = reconstruct(root)
    need(canonical(record) == raw, "evidence_drift")
    return record


def totals(index):
    exp = index["experiments"]
    ext = index["public_calibration"]
    return dict(
        archive_only=True,
        fresh_native=0,
        new_model_calls=0,
        historical_sessions=exp["primary_attempts"],
        model_deliveries=exp["historical_deliveries"],
        deterministic_controls=exp["controls"]["totals"]["attempts"],
        models=len(exp["models"]),
        historical_products=exp["products"],
        historical_carriers=exp["carrier_count"],
        historical_strata={k: v["totals"] for k, v in exp["strata"].items()},
        development_records=sorted(index["development"]),
        official_tasks=len(ext["tasks"]),
        official_pairs=ext["paired"],
        official_unscored=ext["missing"],
    )


def detail(index, ident):
    exp = index["experiments"]
    entries = {**exp["strata"], "controls": exp["controls"]}
    for k, s in entries.items():
        for cell in s["cells"]:
            for trial in cell["trials"]:
                if trial["id"] == ident:
                    return dict(stratum=k, cap=s["cap"], seconds_limit=s["seconds"], **trial)
    raise ValueError("unknown_session")
