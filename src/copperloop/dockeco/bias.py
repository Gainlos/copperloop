"""Post-selection sensitivity, based on typical data at the test signals only."""

import hashlib
import json
import math
import re

from ..transferlab.contract import need

VOLTS = (3.135, 3.3, 3.465)
TYPES = {
    "CL31A107MQHNNNE": (100, 20, 120, 0.5),
    "CL31A226KPHNNNE": (22, 10, 120, 0.5),
    "CL10A105KO8NNNC": (1, 10, 1000, 1.0),
}


def url(part):
    need(part in TYPES, "device")
    return f"https://product.samsungsem.com/mlcc/{part[:-1]}.do"


def interpolate(points, voltage):
    for (x, y), (u, v) in zip(points, points[1:], strict=False):
        if x <= voltage <= u:
            return round(y + (v - y) * (voltage - x) / (u - x), 4)
    raise ValueError("curve coverage")


def extract(part, html):
    """Read only the public DC bias plot. Keep just three estimates and a series digest."""
    _, _, hz, signal = TYPES[part]
    need(part in html and len(html) < 2000000, "manufacturer")
    curves = []
    for match in re.finditer(r'"selectPartsList"\s*:\s*', html):
        block, _ = json.JSONDecoder().raw_decode(html[match.end() :])
        for view in block or []:
            if view.get("graphType") != "DCBias":
                continue
            need(
                view["degC"] == 25 and view["dsDcFre"] == hz and view["dsDcSign"] == signal,
                "bias_conditions",
            )
            for chart in view["chartList"]:
                if chart["asixYOption"] != "DeltaC":
                    continue
                raw = chart["data"]
                values = sorted((float(r["x"]), float(r["y"])) for r in raw)
                need(
                    3 <= len(values) < 1000
                    and all(math.isfinite(x) and -100 < y < 100 for x, y in values)
                    and all(a[0] < b[0] for a, b in zip(values, values[1:], strict=False)),
                    "bias_series",
                )
                curves.append(
                    dict(
                        url=url(part),
                        hz=hz,
                        signal=signal,
                        temp_c=25,
                        points=len(values),
                        pct=[interpolate(values, v) for v in VOLTS],
                        series_sha256=hashlib.sha256(
                            json.dumps(raw, sort_keys=True).encode()
                        ).hexdigest(),
                    )
                )
    need(len(curves) == 1, "bias_count")
    return curves[0]


def sensitivity(curves):
    need(curves.keys() == TYPES.keys(), "parts")
    for k, row in curves.items():
        _, _, hz, signal = TYPES[k]
        need(
            row["url"] == url(k)
            and row["temp_c"] == 25
            and row["hz"] == hz
            and row["signal"] == signal
            and len(row["pct"]) == len(VOLTS)
            and all(type(x) in (float, int) and -100 < x <= 0 for x in row["pct"]),
            "bias",
        )
    estimates = []
    for i, v in enumerate(VOLTS):
        new, old, decoupling = [TYPES[key][0] * (1 + curves[key]["pct"][i] / 100) for key in TYPES]
        # Conditional only. Manufacturing tolerance need not scale the plotted curve.
        estimates.append(
            dict(
                mv=round(v * 1000),
                old_uf=round(3 * old + decoupling, 6),
                revised_uf=round(new + 2 * old + decoupling, 6),
                revised_with_tolerance_uf=round(0.8 * new + 0.9 * (2 * old + decoupling), 6),
                substituted_uf=round(new, 6),
            )
        )
    return estimates
