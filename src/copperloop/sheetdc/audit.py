"""Audit archive integrity separately from rerunning native checks and sparse solves."""

import math
from pathlib import Path

from ..blind.workorder import digest
from ..docking import archive, contract
from ..revision import core
from ..transferlab.contract import need
from . import measure, native

LOCK = "463a611e8fb986b322456e9487eff088a1145950bca583998fde29abee7f800e"


def specification(folder):
    sources = ("audit", "measure", "native", "shapes", "solver")
    bodies = {}
    for name in sources:
        text = Path(__file__).with_name(name + ".py").read_text()
        if name == "audit":
            text = text.replace(f'LOCK = "{LOCK}"', 'LOCK = "TBD"', 1)
        bodies[name] = digest(text.encode())
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        sources=bodies,
        input=archive.POLICY,
        cases=list(native.CASES),
        settings=list(measure.configurations()),
        naive=measure.analytic(),
    )


def span(values):
    return [min(values), max(values)]


def width(interval):
    return interval[1] - interval[0]


def bounds(values):
    lines = [row["readings"][-1] for row in values]
    result = dict(
        bias_ma=span([r["bias_ma"] for r in lines]),
        loss_uv=span([r["copper_loss_uv"] for r in lines]),
        voltage_mv=span([r["terminal_mv"] for r in lines]),
        sense_uv=span([r["added_uv"] for r in lines]),
        resistance={k: span([v[k] for v in values]) for k in values[0] if k.endswith("_mohm")},
        kcl_na=max(v["kcl_na"] for v in values),
        energy_nw=max(v["energy_nw"] for v in values),
    )
    result["alert"] = (
        width(result["bias_ma"]) > 0.1 or width(result["loss_uv"]) > 1000 or result["kcl_na"] > 1000
    )
    return result


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _check(net, s):
    if "issue" in s:
        need(
            s.keys() == {"issue"}
            and s["issue"]
            in {
                "singular",
                "open_port",
                "maximum_principle",
                "barrel",
                "pad",
                "source_sink",
                "unmeshed",
            },
            "issue",
        )
        return
    need(s.keys() == {"nodes", "active", "islands", "mv", "kcl_na", "power_error_nw"}, "solution")
    need(
        all(type(s[k]) is int for k in ("nodes", "active", "islands"))
        and 2 <= s["active"] <= s["nodes"]
        and 0 <= s["islands"] <= s["nodes"] - s["active"],
        "size",
    )
    need(all(_number(s[k]) and s[k] >= 0 for k in ("power_error_nw", "kcl_na")), "residual")
    taps = s["mv"]
    plus, minus, *_ = measure.PORTS[net]
    need(
        taps.keys() == set(measure.PORTS[net])
        and all(_number(x) for x in taps.values())
        and taps[minus] == 0
        and taps[plus] > 0
        and min(taps.values()) >= -1e-7
        and max(taps.values()) <= taps[plus] + 1e-7,
        "voltage",
    )


def _row(r, setting, case, cache, used):
    need(
        r.keys() == setting.keys() | {"keys", "outcome", "values"}
        and contract.pin({k: r[k] for k in setting}) == contract.pin(setting),
        "observation",
    )
    keys = r["keys"]
    need(keys.keys() == ({"SENSE"} if case == "open" else measure.PORTS.keys()), "nets")
    results = {}
    for net, key in keys.items():
        need(type(key) is str and len(key) == 64 and key in cache, "missing")
        index = (
            net,
            setting["um"],
            setting["phase"],
            "full" if net == "VOUT" else setting["contact"],
        )
        need(used.setdefault(key, index) == index, "alias")
        _check(net, cache[key])
        results[net] = cache[key]
    failed = any("issue" in s for s in results.values())
    status = "unmeasurable" if failed else "unexpected_path" if case == "open" else "measured"
    need(r["outcome"] == status, "outcome")
    computed = measure.reduce(results) if status == "measured" else None
    need(contract.pin(computed) == contract.pin(r["values"]), "values")
    return computed


def _summary(data):
    rows = data["cases"]
    cache = data["cache"]
    need(data.keys() == {"scipy", "cases", "cache"} and len(rows) == len(native.CASES), "runs")
    used = {}
    models = {}
    total = 0
    open_result = None
    for row, k in zip(rows, native.CASES, strict=True):
        need(row["case"] == k, "order")
        d = row["native"]
        need(
            d["version"] == "10.0.8"
            and d["segments"] == (43 if k == "open" else 44)
            and d["vias"] == (17 if k == "single_return" else 18)
            and d["zones"] == 3,
            "native",
        )
        need(
            not d["errors"] and not d["parity"] and d["unconnected"] == int(k == "open"),
            "unexpected_drc",
        )
        need(row["status"] == ("open" if k == "open" else "admitted"), "status")
        trials = row["observations"]
        need(len(trials) == 12, "schedule")
        total += len(trials)
        for r, setting in zip(trials, measure.configurations(), strict=True):
            _row(r, setting, k, cache, used)
        if k == "open":
            open_result = sum(cache[o["keys"]["SENSE"]].get("issue") == "open_port" for o in trials)
            continue
        models[k] = {}
        for contact in measure.CONTACTS:
            selected = [o for o in trials if o["contact"] == contact]
            complete = all(o["values"] is not None for o in selected)
            models[k][contact] = dict(
                missing=sum(o["values"] is None for o in selected),
                all=bounds([o["values"] for o in selected]) if complete else None,
                fine=bounds([o["values"] for o in selected if o["um"] <= 75]) if complete else None,
            )
    need(used.keys() == cache.keys(), "unknown_solution")
    return dict(
        models=models,
        observations=total,
        unique=len(cache),
        open_detected=open_result,
        max_nodes=max((s.get("nodes", 0) for s in cache.values()), default=0),
        analytic=measure.analytic(),
    )


def summary(data):
    try:
        return _summary(data)
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError) as e:
        raise ValueError("trial_data") from e


def load(folder):
    record = core._read_record(folder / "study.json")
    need(contract.pin(record) == LOCK, "study")
    need(contract.pin(record["policy"]) == contract.pin(specification(folder)), "policy")
    archive.load(folder.parent / "v72")
    need(contract.pin(summary(record["data"])) == contract.pin(record["summary"]), "aggregate")
    return record
