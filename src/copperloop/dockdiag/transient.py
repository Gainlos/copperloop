"""ngspice reference experiment for the open interval preceding a regulator response."""

import math
from itertools import product

from ..transferlab.contract import need
from . import electrical as e

STEPS_NS = (50, 10)


def tag(t, old, fraction, delay):
    return f"v{t}a{old}c{fraction}t{delay}"


def deck(step_ns):
    need(step_ns in STEPS_NS, "step")
    out = ["First part of the dock load step", ".options abstol=1p reltol=1e-8 vntol=1e-9"]
    # The ideal supply current and load are independent. A pure voltage offset
    # in the capacitor's initial condition shifts all contact voltages equally.
    for i, (t, (old, new), fraction) in enumerate(product(e.TEMP, e.SWINGS, e.FRACTION)):
        resistance = e.resistance(t, new > old)
        cap = e.CAP_UF * fraction / 100
        out.extend(
            [
                f"Icontrol{i} 0 p{i} {old}m",
                f"Cbulk{i} c{i} 0 {cap}u ic=3.3",
                f"Resr{i} p{i} c{i} {e.ESR_MOHM}m",
                f"Rfeed{i} p{i} a{i} {e.LEADS_MOHM}m",
                f"Ipen{i} a{i} b{i} PWL(0 {old}m 1u {old}m {1000 + e.SLEW_NS}n {new}m)",
                f"Rsense{i} b{i} 0 {resistance:.12f}m",
                f"Emeasure{i} out{i} 0 a{i} b{i} 1",
            ]
        )
        for delay in e.DELAY:
            at = 1000 + e.SLEW_NS // 2 + delay * 1000
            out.append(f".measure tran {tag(t, old, fraction, delay)} FIND v(out{i}) AT={at}n")
    out.extend([f".tran {step_ns}n 22u 0 {step_ns}n UIC", ".end", ""])
    return "\n".join(out).encode("ascii")


def score(results):
    expected = {
        tag(t, old, c, d) for t, (old, _), c, d in product(e.TEMP, e.SWINGS, e.FRACTION, e.DELAY)
    }
    need(results.keys() == {str(n) for n in STEPS_NS}, "resolutions")
    for obs in results.values():
        need(
            obs.keys() == expected
            and all(
                type(v) is int and 1000000 < v < 5000000 and math.isfinite(v) for v in obs.values()
            ),
            "signals",
        )
    rows = e.grid()
    for r in rows:
        key = tag(r["temp_c"], r["old_ma"], r["effective_pct"], r["delay_us"])
        observed = [res[key] + round(1000 * (r["initial_mv"] - 3300)) for res in results.values()]
        r.update(
            step_uv=abs(observed[0] - observed[1]),
            error_uv=max(abs(x - round(r["end_mv"] * 1000)) for x in observed),
            disagreement=any(
                (e.SCALE[0] * 1000 <= x <= e.SCALE[1] * 1000) != r["within"] for x in observed
            ),
        )
    return rows
