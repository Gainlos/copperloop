"""Conditional SNS07 divider/RC fixture. It does not model the op-amp or LED.

The analytical step response and periodic ripple are checked against two separate
zero-start ngspice transients. The simulator sees components and stimuli only.
"""

import hashlib
import itertools
import json
import math
import os
import re
import shutil
import subprocess
from decimal import Context, Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory

SCHEMA = "sns07.passive-window.v1"
SPICE = "44.2"
PERIOD = 50e-6
STEP = 1e-6
HIGH = 3.3
TOLERANCE = {"gain": 1e-6, "t95_ms": 0.001, "ripple_mv_pp": 0.005, "source_peak_ma": 0.0001}
LIMITS = {
    "gain_min": 0.190,
    "gain_max": 0.205,
    "t95_max_ms": 15.0,
    "ripple_max_mv_pp": 3.6,
    "source_peak_max_ma": 0.34,
}
# Enumeration order (and the open load represented by None) is part of the report.
CORNERS = tuple(itertools.product((0.99, 1.01), (0.99, 1.01), (0, 100), (1e6, None), (0.8, 1.2)))


class _Unresolved(RuntimeError):
    pass


def _value(cap_uf):
    if type(cap_uf) not in (float, int) or not math.isfinite(cap_uf) or cap_uf <= 0:
        raise ValueError("expected a positive, finite nominal capacitance in microfarads")
    return float(cap_uf)


def _base(cap_uf, method):
    return dict(
        schema=SCHEMA,
        method=method,
        cap_uf=cap_uf,
        corners=len(CORNERS),
        scope="Assumed passive fixture only. No manufacturer or whole-product qualification.",
        assumptions=dict(
            R8_ohm=10000,
            R11_ohm=2490,
            independent_resistor_fraction=0.01,
            effective_capacitance_fraction=0.20,
            source_ohm=[0, 100],
            load_ohm=[1e6, None],
            low_v=0,
            high_v=HIGH,
            pwm_hz=20000,
            pwm_duty=0.5,
            step="0 V initial, t95 relative to the final output; separate from periodic PWM",
        ),
        limits=LIMITS.copy(),
    )


def _result(cap_uf, method, measurements):
    ranges = {
        key: [min(row[key] for row in measurements), max(row[key] for row in measurements)]
        for key in TOLERANCE
    }
    gates = dict(
        gain=ranges["gain"][0] >= LIMITS["gain_min"] and ranges["gain"][1] <= LIMITS["gain_max"],
        t95=ranges["t95_ms"][1] <= LIMITS["t95_max_ms"],
        ripple=ranges["ripple_mv_pp"][1] <= LIMITS["ripple_max_mv_pp"],
        peak=ranges["source_peak_ma"][1] <= LIMITS["source_peak_max_ma"],
    )
    passed = all(gates.values())
    return _base(cap_uf, method) | dict(
        status="pass" if passed else "electrical_failure",
        passed=passed,
        gates=gates,
        ranges=ranges,
        measurements=measurements,
    )


def _row(i, gain, t95_ms, ripple_mv_pp, source_peak_ma):
    r8, r11, source, load, c = CORNERS[i]
    return dict(
        corner=i,
        r8_factor=r8,
        r11_factor=r11,
        source_ohm=source,
        load_ohm=load,
        c_factor=c,
        gain=gain,
        t95_ms=t95_ms,
        ripple_mv_pp=ripple_mv_pp,
        source_peak_ma=source_peak_ma,
    )


def _response(tau):
    # The public receipts are compared byte for byte across macOS and Linux.
    # libm tanh() can differ by one ULP, which propagates into max_abs_error.
    with localcontext(Context(prec=40)):
        time = Decimal.from_float(tau)
        decay = (-Decimal("0.000025") / time).exp()
        return float(1000 * Decimal(20).ln() * time), float((1 - decay) / (1 + decay))


def evaluate(cap_uf: float) -> dict:
    """Exact first-order solution over 32 discrete fixtures, without an EDA engine."""
    cap = _value(cap_uf)
    rows = []
    for i, (r8, r11, source, load, c) in enumerate(CORNERS):
        top = 10000 * r8 + source
        bottom = 1 / (1 / (2490 * r11) + (1 / load if load else 0))
        gain = bottom / (top + bottom)
        tau = (top * gain) * (cap * 1e-6 * c)
        if not 0 < tau < float("inf") or not math.isfinite(3000 * tau):
            raise ValueError("unrepresentable time constant")
        t95, ripple_fraction = _response(tau)
        rows.append(
            _row(
                i,
                gain,
                t95,
                HIGH * 1000 * gain * ripple_fraction,
                1000 * HIGH / top,
            )
        )
    return _result(cap, "analytical", rows)


def _schedule(cap, pwm):
    # Fixed time per nominal uF. No gain, crossing, fitted initial voltage or
    # predicted ripple is passed to the simulator. tstart discards output only.
    if pwm:
        burn = max(12, math.ceil(1000 * cap)) * PERIOD
        return 2e-6, burn + 4 * PERIOD, burn
    return cap * 1e-5, STEP + cap * 0.060, 0.0


def _deck(cap, pwm):
    stimulus = "PULSE(0 3.3 1u 1n 1n 24.999u 50u)" if pwm else "PWL(0 0 1u 0 1.001u 3.3)"
    lines = ["SNS07 independent passive fixtures"]
    channels = []
    for i, (r8, r11, source, load, c) in enumerate(CORNERS):
        # A separate source per circuit makes its current a directly measured vector.
        lines.append(f"Vs{i} in{i} 0 {stimulus}")
        if source:
            lines.append(f"Rsrc{i} in{i} led{i} {source}")
        pin = f"led{i}" if source else f"in{i}"
        lines.extend(
            [
                f"R8x{i} {pin} ctrl{i} {10000 * r8:.15g}",
                f"R11x{i} ctrl{i} 0 {2490 * r11:.15g}",
                f"C5x{i} ctrl{i} 0 {cap * c * 1e-6:.16g}",
            ]
        )
        if load is not None:
            lines.append(f"Rload{i} ctrl{i} 0 {load:.15g}")
        channels.append(f"v(ctrl{i})")
    if not pwm:
        channels.extend(f"i(vs{i})" for i in range(len(CORNERS)))
    channels.append("v(in0)")
    vectors = " ".join(channels)
    step, stop, start = _schedule(cap, pwm)
    lines.extend(
        [
            ".options reltol=1e-9 abstol=1e-15 vntol=1e-12",
            ".control",
            "set numdgt=16",
            "set wr_singlescale",
            "set wr_vecnames",
            "save " + vectors,
            f"tran {step:.16g} {stop:.16g} {start:.16g} {step:.16g}",
            "wrdata trace.txt " + vectors,
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n", ["time", *channels]


def _require(condition, code):
    if not condition:
        raise _Unresolved(code)


def _invoke(exe, folder, *args):
    proc = subprocess.run(
        [exe, "-n", *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=90,
        check=False,
        env={
            "LC_ALL": "C",
            "HOME": str(folder.resolve()),
            "PATH": os.defpath,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
    )
    _require(proc.returncode == 0, "ngspice_exit")
    text = proc.stdout.decode(errors="replace")
    _require(
        not re.search(r"(?im)^\s*(?:fatal|error|warning|aborted)\b", text), "ngspice_diagnostic"
    )
    return text


def _trace(exe, folder, cap, pwm):
    deck, channels = _deck(cap, pwm)
    folder.mkdir()
    (folder / "experiment.cir").write_text(deck, encoding="ascii")
    _invoke(exe, folder, "-b", "experiment.cir")
    with (folder / "trace.txt").open(encoding="ascii") as stream:
        _require(stream.readline().split() == channels, "probe_header")
        data = {name: [] for name in channels}
        for line in stream:
            values = list(map(float, line.split()))
            _require(
                len(values) == len(channels) and all(map(math.isfinite, values)), "probe_values"
            )
            for name, value in zip(channels, values, strict=True):
                data[name].append(value)
    t = data["time"]
    _, stop, start = _schedule(cap, pwm)
    _require(
        len(t) > 10
        and all(x < y for x, y in itertools.pairwise(t))
        and t[0] <= start + 2.1e-6
        and abs(t[-1] - stop) < 1e-11,
        "incomplete_transient",
    )
    drive = data["v(in0)"]
    _require(abs(min(drive)) < 1e-8 and abs(max(drive) - HIGH) < 1e-8, "drive_voltage")
    return data


def _observations(step, pwm):
    t = step["time"]
    end = pwm["time"][-1]
    windows = [
        [
            j
            for j, time in enumerate(pwm["time"])
            if end - (k + 1) * PERIOD <= time < end - k * PERIOD
        ]
        for k in (0, 1)
    ]
    _require(all(len(w) > 10 for w in windows), "pwm_window")
    rows = []
    for i in range(len(CORNERS)):
        node = f"v(ctrl{i})"
        v = step[node]
        current = step[f"i(vs{i})"]
        j = next((j for j, value in enumerate(v) if value >= 0.95 * v[-1]), None)
        _require(j is not None and j > 0, "missing_step_crossing")
        last, prior = ([pwm[node][n] for n in w] for w in windows)
        rows.append(
            dict(
                corner=i,
                initial_v=v[0],
                dc_v=v[-1],
                late_v=v[len(v) * 9 // 10],
                minimum_source_a=min(current),
                before_s=t[j - 1],
                before_v=v[j - 1],
                after_s=t[j],
                after_v=v[j],
                high_v=max(last),
                low_v=min(last),
                previous_high_v=max(prior),
                previous_low_v=min(prior),
            )
        )
    return rows


def _measure(i, obs, cap):
    keys = {
        "corner",
        "initial_v",
        "dc_v",
        "late_v",
        "minimum_source_a",
        "before_s",
        "before_v",
        "after_s",
        "after_v",
        "high_v",
        "low_v",
        "previous_high_v",
        "previous_low_v",
    }
    _require(
        type(obs) is dict
        and obs.keys() == keys
        and type(obs["corner"]) is int
        and obs["corner"] == i
        and all(type(x) in (int, float) and math.isfinite(x) for x in obs.values()),
        "invalid_observation",
    )
    start, stop = obs["before_s"], obs["after_s"]
    a, b = obs["before_v"], obs["after_v"]
    dc = obs["dc_v"]
    _require(
        abs(obs["initial_v"]) <= 1e-9
        and 0 < dc < HIGH
        and abs(dc - obs["late_v"]) <= 1e-7
        and obs["minimum_source_a"] < 0,
        "unsettled_step",
    )
    _require(
        STEP <= start < stop
        and stop - start <= cap * 1.001e-5
        and 0 <= a <= 0.95 * dc <= b <= dc
        and a < b,
        "crossing_bracket",
    )
    crossing = start + (0.95 * dc - a) / (b - a) * (stop - start)
    hi, lo = obs["high_v"], obs["low_v"]
    _require(
        0 <= lo < hi <= dc
        and abs(hi - obs["previous_high_v"]) <= 1e-7
        and abs(lo - obs["previous_low_v"]) <= 1e-7,
        "unsettled_pwm",
    )
    return _row(
        i, dc / HIGH, (crossing - STEP) * 1000, (hi - lo) * 1000, -1000 * obs["minimum_source_a"]
    )


def _evidence(cap, rows, version):
    return dict(
        ngspice=version,
        observations=rows,
        observations_sha256=hashlib.sha256(
            json.dumps(rows, sort_keys=True, allow_nan=False).encode()
        ).hexdigest(),
        absolute_tolerance=TOLERANCE.copy(),
        settling_tolerance_v=1e-7,
        transients=dict(
            initial="zero-bias operating point; no UIC or preset capacitor voltage",
            edges_ns=1,
            step_onset_s=STEP,
            pwm_record_start_s=_schedule(cap, True)[2],
            pwm_stop_s=_schedule(cap, True)[1],
            step_stop_s=_schedule(cap, False)[1],
        ),
        deck_sha256={
            name: hashlib.sha256(_deck(cap, pwm)[0].encode()).hexdigest()
            for name, pwm in (("step", False), ("pwm", True))
        },
    )


def _failure(cap, version, error):
    return (
        _base(cap, "ngspice")
        | _evidence(cap, [], version)
        | dict(
            status="unresolved",
            passed=None,
            gates={},
            ranges={},
            measurements=[],
            errors=[error],
            max_abs_error={},
        )
    )


def _recompute(cap, observations):
    _require(type(observations) is list and len(observations) == len(CORNERS), "corner_count")
    measured = [_measure(i, row, cap) for i, row in enumerate(observations)]
    model = evaluate(cap)
    native = _result(cap, "ngspice", measured)
    discrepancies = {
        metric: max(
            abs(a[metric] - b[metric]) for a, b in zip(measured, model["measurements"], strict=True)
        )
        for metric in TOLERANCE
    }
    errors = [f"disagreement_{k}" for k, limit in TOLERANCE.items() if discrepancies[k] > limit]
    if native["gates"] != model["gates"]:
        errors.append("gate_disagreement")
    if errors:
        native.update(status="unresolved", passed=None)
    return (
        native
        | _evidence(cap, observations, SPICE)
        | dict(errors=errors, max_abs_error=discrepancies)
    )


def verify_spice(cap_uf: float, out: Path) -> dict:
    """Use PATH's ngspice in the caller's offline sandbox. Return a portable receipt."""
    cap = _value(cap_uf)
    version = None
    try:
        exe = shutil.which("ngspice")
        _require(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        out.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out) as tmp:
            root = Path(tmp)
            match = re.search(r"\bngspice-([0-9]+(?:\.[0-9]+)*)\b", _invoke(exe, root, "--version"))
            version = match[1] if match else None
            _require(version == SPICE, "ngspice_version")
            step = _trace(exe, root / "step", cap, False)
            pwm = _trace(exe, root / "pwm", cap, True)
            rows = _observations(step, pwm)
            return _recompute(cap, rows)
    except _Unresolved as exc:
        return _failure(cap, version, str(exc))
    except subprocess.TimeoutExpired:
        return _failure(cap, version, "ngspice_timeout")
    except (OSError, ValueError, ArithmeticError) as exc:
        return _failure(cap, version, type(exc).__name__)


def audit_spice(cap_uf: float, report: dict) -> dict:
    """Recompute stored evidence, without claiming to reproduce the native execution."""
    cap = _value(cap_uf)
    try:
        if report["observations"]:
            fresh = _recompute(cap, report["observations"])
        else:
            (error,) = report["errors"]
            _require(isinstance(error, str) and bool(error), "error_code")
            fresh = _failure(cap, report["ngspice"], error)
        expected = json.dumps(fresh, sort_keys=True, allow_nan=False)
        _require(expected == json.dumps(report, sort_keys=True, allow_nan=False), "receipt_drift")
        return fresh
    except (TypeError, ValueError, KeyError, _Unresolved, OverflowError) as exc:
        raise ValueError("invalid or inconsistent ngspice evidence") from exc
