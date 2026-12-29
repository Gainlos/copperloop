"""Rebuild the self-contained ECO dashboard without launching KiCad."""

import json
from pathlib import Path
from statistics import mean

from .controls import MODES
from .dataset import ORDERS, VERSION
from .verifier import lengths, quality


def audit_grade(o, originals, row):
    checks = row["checks"]
    review = row["review"]
    if (
        (row["case"], row["board"]) != (o.id, o.board)
        or not checks
        or any(type(v) is not bool for v in checks.values())
        or row["passed"] is not all(checks.values())
        or checks["connected"] != (row["unconnected"] == 0)
        or checks["drc"] != (row["errors"] == 0)
    ):
        raise ValueError("Invalid ECO measurement")
    if review is None:
        routes = row["routes"]
        for name, route in routes.items():
            measured = lengths(originals[name]["segments"], route["segments"])
            if any(route[k] != v for k, v in measured.items()):
                raise ValueError("Track lengths do not match the saved centerlines")
        if (
            set(routes) != set(o.nets)
            or checks["no_dangling"] != (not row["warnings"].get("track_dangling", 0))
            or checks["target"] != (row["pose"] == o.target.model_dump())
            or checks["locality"] != (row["outside_mm2"] <= o.outside_limit)
            or checks["route_geometry"] != all(r["spec"] and r["clear"] for r in routes.values())
            or checks["route_connectivity"] != all(r["connected"] for r in routes.values())
            or set(checks)
            != {
                "drc",
                "connected",
                "target",
                "preserved",
                "locks",
                "placement",
                "route_geometry",
                "route_connectivity",
                "no_dangling",
                "locality",
            }
        ):
            raise ValueError("Invalid repair evidence")
    elif (
        checks["named_net"] != (review == o.frozen_net)
        or (checks["conflict"] and not o.frozen_net)
        or row["routes"]
        or row["pose"] != o.start.model_dump()
        or set(checks) != {"drc", "connected", "conflict", "named_net", "unchanged"}
    ):
        raise ValueError("Invalid review evidence")
    score = 0
    if row["passed"]:
        score = 100 if review else quality(row["routes"])
    if score != row["score"]:
        raise ValueError("Incorrect ECO score")


def audit(data):
    keys = list(data["orders"])
    if (
        not keys
        or data["dataset"] != VERSION
        or any(k not in ORDERS or data["orders"][k] != ORDERS[k].public() for k in keys)
    ):
        raise ValueError("Unexpected work order")
    expected = [(k, m) for k in keys for m in MODES]
    originals = {}
    for row, (key, mode) in zip(data["rows"], expected, strict=True):
        o = ORDERS[key]
        if row["mode"] != mode or (
            row["review"] is not None and (mode != "selective" or row["review"] != o.frozen_net)
        ):
            raise ValueError("Unexpected calibration decision")
        if mode == "noop":
            originals[key] = row["routes"]
        audit_grade(o, originals[key], row)
    return {
        mode: dict(
            n=len(group),
            passed=sum(r["passed"] for r in group),
            clean_failed=sum(
                not r["passed"] and not r["errors"] and not r["unconnected"] for r in group
            ),
            mean=round(mean(r["score"] for r in group), 3),
        )
        for mode in MODES
        if (group := [r for r in data["rows"] if r["mode"] == mode])
    }


def report(root, data, validate_only=False):
    try:
        stats = audit(data)
    except (TypeError, KeyError, AttributeError, ArithmeticError) as exc:
        raise ValueError("Malformed ECO evidence") from exc
    if validate_only:
        return
    render(root, data, stats, "report.html")


def render(root, data, stats, filename):
    (root / "statistics.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    template = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    for marker, resource in (
        ("__STUDY_CSS__", "study.css"),
        ("__CHOICES_CSS__", "choices.css"),
        ("__PAIRED_OVERVIEW__", "paired_overview.css"),
        ("__PAIR_STYLE__", "pair_plot.css"),
        ("__PAIR_PLOT__", "pair_plot.js"),
    ):
        if marker in template:
            contents = Path(__file__).with_name(resource).read_text(encoding="utf-8")
            template = template.replace(
                marker, contents.removesuffix("\n") if resource.startswith("pair_") else contents
            )
    if filename == "stress.html":
        from .paired.protocols import (
            ASPECT,
            FIXTURE_SIZES,
            PERSISTENCE,
            REDIRECT,
            THERMOSTAT,
            TRANSVERSE,
        )

        # The illustration is report-only. Never add fixed neighbours to solver inputs.
        setup, frame = "", ""
        if data["protocol"] in (
            THERMOSTAT,
            PERSISTENCE,
            FIXTURE_SIZES,
            REDIRECT,
            ASPECT,
            TRANSVERSE,
        ):
            setup = Path(__file__).with_name("fixture.js").read_text(encoding="utf-8")
            frame = "focusSites();"
            path = Path(__file__).with_name("fixture_geometry.json")
            shapes = json.loads(path.read_bytes())
            if data["protocol"] in (FIXTURE_SIZES, REDIRECT, ASPECT, TRANSVERSE):
                if data["protocol"] == REDIRECT:
                    from .paired.cross import MIDPOINTS

                    data = dict(data, fresh=[k for k in data["cases"] if k in MIDPOINTS])
                setup += Path(__file__).with_name("sizes.js").read_text(encoding="utf-8")
                frame += "showSizes();"
                shapes = {k: shapes["E14"] for k in data["cases"]}
            data = dict(data, courtyards={k: shapes[k] for k in data["cases"]})
        template = template.replace("/*__SETUP__*/", setup).replace("/*__FRAME__*/", frame)
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    (root / "index.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")
    print((root / "index.html").as_uri())
