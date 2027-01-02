"""Build one self-contained offline report from independently checked study archives."""

import json
from pathlib import Path

from ..comparison import archive as repeated
from ..comparison import readback
from ..expansion import precision, sensitivity
from ..expansion import spec as supply
from ..fabrication import view as fabrication
from ..indicator import boundary
from ..replacement import assessment, spec, study
from . import audit, ledger, lineage, review
from .pack import digest, require


def explorer():
    # Labelled analytical predictions, including choices absent from the measured controls.
    options = {}
    for key in spec.BASES:
        options[key] = [
            {k: v for k, v in row.items() if k in ("gates", "sku", "angle", "coverage", "peak_a")}
            for row in assessment.candidates(key).values()
        ]
    return dict(contract=spec.public(), options=options, controls=study.controls())


def contents(root):
    archive = root / "v27/ledger"
    totals = ledger.check(root, archive)
    data = audit.read(archive / "cards.json")
    provenance = lineage.audit(root, cached_cards=data["records"])
    sources = {key: audit.read(root / s["path"]) for key, s in data["sources"].items()}
    for item in data["records"]:
        record = ledger.pointer(sources[item["archive"]], item["pointer"][1:])
        item["observed"] = record
    rows = []
    census = precision.review(root / "v23/census/refined", rows_out=rows)
    require(census["accepted"] and len(rows) == census["reviewed"]["count"], "Incomplete census")
    study = dict(**sensitivity.evaluate(rows), review_sha256=digest(census))
    require(
        digest(study) == digest(audit.read(root / "v32/sensitivity.json")),
        "Gate sensitivity mismatch",
    )
    options = [
        {
            k: r[k]
            for k in (
                "id",
                "tap",
                "r",
                "c",
                "eligible",
                "nominal",
                "passed",
                "gates",
                "unit_cents",
                "marginal",
                "failed_points",
            )
        }
        for r in rows
    ]
    transport = audit.check(root / "v20/controls")
    paired = repeated.check(root / "v24/paired")
    observed = readback.check(root / "v28/controls")
    selfcheck = audit.read(root / "v28/controls/paired/summary.json")
    require(
        all(
            not row["unmeasured"] and not row["missing_reference"]
            for row in observed["arms"].values()
        ),
        "Incomplete paired self-checks",
    )
    trace = review.check(root / "v22/controls")
    grid = boundary.check(root / "v26/controls")
    require(trace["accepted"] and grid["accepted"], "Incomplete input audit")
    production = explorer()
    production["census"] = sources["v25"]["census"]
    return dict(
        totals=totals,
        lineage=provenance,
        ledger=data,
        transport=transport,
        paired=paired,
        selfcheck=dict(report=observed, paired=selfcheck),
        cam=fabrication.contents(root / "v30/controls"),
        trace=trace,
        grid=grid,
        supply=dict(
            summary=census,
            sensitivity=study,
            options=options,
            resistors=supply.STOCK_R,
            capacitors=supply.STOCK_C,
            taps=supply.TAPS,
        ),
        production=production,
    )


def page(data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    template = Path(__file__).with_name("report.html").read_text(encoding="utf8")
    require(template.count("__BENCHMARK_DATA__") == 1, "Report template missing")
    return template.replace(
        "__BENCHMARK_DATA__", raw.replace("<", "\\u003c").replace("&", "\\u0026")
    )


def render(root, out):
    data = contents(root)
    body = page(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as stream:
        stream.write(body)
    return dict(
        protocol="copperloop-offline-review-1",
        content_sha256=digest(data),
        trials=data["totals"]["trials"],
        requirements=data["totals"]["requirements"],
        design_points=len(data["supply"]["options"]),
    )
