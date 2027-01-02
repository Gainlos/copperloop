"""Model gates, witness checks and a separate engineering-evidence ledger."""

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import deck
from . import network as n


def audit(row):
    case = row["case"]
    need(row["deck"] == digest(deck.build(case, n.circuit(case[1]))), "netlist")
    data = row["trace"]
    need(
        data[0][0] == 0
        and data[-1][0] == row["points"] - 1
        and all(a[0] < b[0] and a[1] <= b[1] for a, b in zip(data[:-1], data[1:], strict=True)),
        "coverage",
    )
    m = row["metrics"]
    vin = [x[6] for x in data]
    need(
        min(vin) == m["minimum"]
        and max(vin) == m["maximum"]
        and vin[0] == m["baseline"]
        and vin[-1] == m["final"],
        "witness",
    )
    need(abs(max(abs(x[7]) for x in data) - m["inlet_peak"]) < 2e-9, "amps")
    need(m["residual_uj"] < 15, "energy balance")
    if case[0] == "pulse":
        need(abs(max(x[9] for x in data) * 1000 - m["clamp_ma"]) < 1e-6, "zener")
    for x in data:
        need(abs(x[2] - x[3] - case[3] * x[10]) < 1e-5, "harness")


def grade(row):
    event, kind, *_ = row["case"]
    v = row["metrics"]
    fail = []
    if event == "pulse":
        if v["maximum"] > 65:
            fail.append("vin_peak")
        if v["minimum"] < 20:
            fail.append("load_range")
        if v["recovery"] > 0.01 * v["baseline"]:
            fail.append("input_recovery")
    else:
        if v["late_min"] < -0.30 or v["late_max"] > 1:
            fail.append("reverse_bus")
        if v["late_ma"] >= 1:
            fail.append("reverse_current")
    if kind != "diode" and (v["vgs"] > 20 or v["vds"] > 100):
        fail.append("switch_rating")
    return fail


def supported(m):
    a, b = m["plateau"]
    return 4 <= a <= b <= 19


def report(data):
    need([tuple(x["case"]) for x in data] == n.cases(), "cases")
    groups = {}
    for row in data:
        event, kind, *_ = row["case"]
        groups.setdefault(kind, {}).setdefault(event, []).append(row)
    stats = {}
    eligible = []
    for variant, events in groups.items():
        results = {}
        for event, rows in events.items():
            obs = [r["metrics"] for r in rows]
            ok = [r for r in rows if not grade(r)]
            stats1 = dict(
                cases=len(rows),
                passed=len(ok),
                failures=sorted({f for r in rows for f in grade(r)}),
            )
            if event == "reverse":
                stats1.update(
                    min_voltage=min(r["late_min"] for r in obs),
                    max_voltage=max(r["late_max"] for r in obs),
                    max_ma=max(r["late_ma"] for r in obs),
                )
            else:
                common = [x for x in rows if x["case"][2] in ("nominal", "early", "late")]
                stats1.update(
                    common=sum(not grade(r) for r in common),
                    peak=max(r["maximum"] for r in obs),
                    diagnostic=sum(supported(r) for r in obs),
                    range_ma=[min(r["plateau"][0] for r in obs), max(r["plateau"][1] for r in obs)],
                    peak_w={k: max(r["power_peak"][k] for r in obs) for k in obs[0]["power_peak"]},
                    energy_mj={k: max(r["energy_mj"][k] for r in obs) for k in obs[0]["energy_mj"]},
                    peak_input_a=max(r["inlet_peak"] for r in obs),
                )
            results[event] = stats1
        stats[variant] = results
        if (
            set(events) == {"pulse", "reverse"}
            and all(v["passed"] == v["cases"] for v in results.values())
            and results["pulse"]["diagnostic"] == results["pulse"]["cases"]
        ):
            eligible.append((results["pulse"]["peak_w"]["clamp"], variant))
    return dict(
        groups=stats,
        samples=sum(r["points"] for r in data),
        count=len(data),
        max_residual_uj=max(r["metrics"]["residual_uj"] for r in data),
        selected=min(eligible)[1] if eligible else None,
        unknown=[
            "zener_duration_temperature",
            "pass_soa_thermal",
            "bias_capacitance",
            "startup",
            "converter_rails",
            "lamp_recovery",
        ],
    )
