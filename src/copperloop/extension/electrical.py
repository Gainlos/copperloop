"""Independent passive SNS07 extension bench. Run verify in an offline sandbox.

The caller supplies the parts read back from the approved CAD artifacts. No
candidate selection, layout information or grading oracle enters the circuit.
"""

import hashlib
import itertools
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SPICE = "44.2"
HIGH = 3.3
ONSET = 1e-6
PERIOD = 50e-6
BURN = 0.150
PWM_DRIFT = 2e-6
MEAN_ERROR = 2e-4
PORTS = ("ctrl", "mon")
MODES = ("dc", "fault", "step", "pwm")
CASES = (
    *itertools.product((0, 100), (1e6, 10e6), ((0.99, 0.80), (1.01, 1.20))),
    (100, 1e6, (1, 1)),
)
NODES = {"/LED_PWM": "led", "GND": "0", "/MON": "mon", **{f"/T{k}": f"t{k}x" for k in range(1, 5)}}
VALUES = {
    "R": {
        f"{k}k": k * 1000
        for k in (10, 15, 22, 27, 33, 39, 47, 56, 68, 82, 100, 150, 220, 330, 470, 680)
    }
    | {"1M": 1000000},
    "C": {f"{k}n": k * 1e-9 for k in (1, 10, 22, 47, 68, 82, 100, 120, 150, 180, 220, 330, 470)}
    | {"1u": 1e-6},
}
LIMITS = {
    "ctrl_gain": [0.19, 0.205],
    "ctrl_t95_ms": [0, 35],
    "ctrl_ripple_mv_pp": [0, 1.3],
    "mon_gain": [0.82, 1],
    "mon_t95_ms": [0, 22],
    "mon_ripple_mv_pp": [0, 12],
    "mon_step_min_v": [-0.05, None],
    "mon_step_max_v": [None, 3.35],
    "fault_current_ma": [0, 0.12],
    "fault_ctrl_gain": [0.19, 0.205],
}


class _Invalid(RuntimeError):
    """An invalid observation is never positive engineering evidence."""


def _require(test, code):
    if not test:
        raise _Invalid(code)


def _json(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _components(parts):
    # Use only trusted numeric values, local node names and generated element IDs.
    if type(parts) is not list or not 2 <= len(parts) <= 6:
        raise ValueError("component_count")
    seen = set()
    cells = []
    for part in parts:
        if type(part) is not dict:
            raise ValueError("invalid_part")
        ref, label, nets = (part.get(k) for k in ("ref", "value", "nets"))
        if (
            type(ref) is not str
            or ref in seen
            or type(label) is not str
            or type(nets) is not list
            or any(type(n) is not str or n not in NODES for n in nets)
        ):
            raise ValueError("invalid_part")
        seen.add(ref)
        if ref == "TP101" and label == "MON" and nets == ["/MON"]:
            continue
        if (
            not re.fullmatch(r"[RC]10[1-5]", ref)
            or label not in VALUES[ref[0]]
            or len(nets) != 2
            or nets[0] == nets[1]
        ):
            raise ValueError("invalid_passive")
        cells.append((ref[0], *sorted(NODES[n] for n in nets), VALUES[ref[0]][label]))
    if "TP101" not in seen:
        raise ValueError("missing_monitor")
    return sorted(cells)


def _dc_network(cells):
    # Capacitors are open at DC. A resistor island coupled only by capacitors
    # has no DC path to a terminal. Keeping it would make .op singular.
    resistors = [cell for cell in cells if cell[0] == "R"]
    reached = {"0", "mon", "led"}
    for _ in resistors:
        for _, a, b, _ in resistors:
            if a in reached or b in reached:
                reached.update((a, b))
    return [cell for cell in resistors if cell[1] in reached]


def _deck(cells, mode):
    static = mode in {"dc", "fault"}
    if static:
        cells = _dc_network(cells)
    stimulus = {"step": "PWL(0 0 1u 0 1.001u 3.3)", "pwm": "PULSE(0 3.3 1u 1n 1n 24.999u 50u)"}.get(
        mode, "3.3"
    )
    lines = ["SNS07 passive extension, isolated fixtures"]
    probes = []
    for i, (rs, load, (rf, cf)) in enumerate(CASES):
        pin = f"led{i}" if rs else f"in{i}"
        lines.append(f"Vs{i} in{i} 0 {stimulus}")
        if rs:
            lines.append(f"Rs{i} in{i} {pin} {rs}")
        lines.extend(
            [
                f"R8x{i} {pin} ctrl{i} 10000",
                f"R11x{i} ctrl{i} 0 2490",
                f"Rold{i} ctrl{i} 0 1000000",
                f"Rprobe{i} mon{i} 0 {load:g}",
            ]
        )
        if not static:
            lines.append(f"C5x{i} ctrl{i} 0 4.7e-6")
        nodes = {n: f"{n}{i}" for n in NODES.values()} | {"0": "0", "led": pin}
        for j, (kind, a, b, value) in enumerate(cells):
            amount = value * (rf if kind == "R" else cf)
            lines.append(f"{kind}add{j}x{i} {nodes[a]} {nodes[b]} {amount:.15g}")
        probes.extend(f"v({node}{i})" for node in PORTS)
        if mode == "fault":
            lines.append(f"Vshort{i} mon{i} 0 0")
            probes.append(f"i(vshort{i})")
    probes.append("v(in0)")
    vectors = " ".join(probes)
    # Zero energy in every capacitor, including floating series pairs. No
    # fitted initial solution, shunt, crossing time or output value is supplied.
    analysis = {
        "step": "tran 20u 150m 0 20u uic",
        "pwm": "tran 1u 150.1m 149.95m 1u uic",
    }.get(mode, "op")
    lines.extend(
        [
            ".options reltol=1e-7 abstol=1e-12 vntol=1e-8",
            ".control",
            "set numdgt=16",
            "set wr_singlescale",
            "set wr_vecnames",
            "save " + vectors,
            analysis,
            "wrdata trace.txt " + vectors,
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n", ["ctrl0" if static else "time", *probes]


def _invoke(exe, cwd, *args):
    result = subprocess.run(
        [exe, "-n", *args],
        cwd=cwd,
        check=False,
        timeout=45,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env={
            "HOME": str(cwd.resolve()),
            "PATH": os.defpath,
            "LC_ALL": "C",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
    )
    _require(result.returncode == 0, "ngspice_exit")
    text = result.stdout.decode(errors="replace")
    _require(
        not re.search(r"(?im)^\s*(?:fatal|error|warning|aborted)\b", text), "ngspice_diagnostic"
    )
    return text


def _trace(exe, folder, spec):
    deck, columns = spec
    folder.mkdir()
    (folder / "bench.cir").write_text(deck, encoding="ascii")
    _invoke(exe, folder, "-b", "bench.cir")
    data = {k: [] for k in columns}
    with (folder / "trace.txt").open(encoding="ascii") as stream:
        _require(stream.readline().split() == columns, "probe_header")
        for line in stream:
            values = list(map(float, line.split()))
            _require(
                len(values) == len(columns) and all(map(math.isfinite, values)), "probe_values"
            )
            for key, value in zip(columns, values, strict=True):
                data[key].append(value)
    return data


def _step(times, volts, dc):
    # Keep the *last* exit and the entire remaining envelope. A first crossing
    # alone would credit a pulse that settles outside the deadline.
    result = dict(initial=volts[0], low=min(volts), high=max(volts), final=volts[-1])
    if dc is None or dc <= 0:
        return result
    last = next(j for j in reversed(range(len(times))) if not 0.95 * dc <= volts[j] <= 1.05 * dc)
    result["outside"] = [times[last], volts[last]]
    if last + 1 < len(times):
        tail = volts[last + 1 :]
        result.update(inside=[times[last + 1], tail[0]], tail=[min(tail), max(tail)])
    return result


def _period(times, values, start):
    # Integrate one complete period including interpolated endpoints.
    def edge(at):
        j = next(j for j, t in enumerate(times) if t >= at - 1e-13)
        if abs(times[j] - at) < 1e-13:
            return values[j]
        return values[j - 1] + (values[j] - values[j - 1]) * (at - times[j - 1]) / (
            times[j] - times[j - 1]
        )

    end = start + PERIOD
    pairs = [
        (start, edge(start)),
        *((t, x) for t, x in zip(times, values, strict=True) if start < t < end),
        (end, edge(end)),
    ]
    v = [v for _, v in pairs]
    area = sum((b - a) * (x + y) / 2 for (a, x), (b, y) in itertools.pairwise(pairs))
    return [min(v), max(v), area / PERIOD]


def _observe(mode, data, dc):
    source = data["v(in0)"]
    if mode in ("dc", "fault"):
        _require(len(source) == 1 and abs(source[0] - HIGH) < 1e-9, "dc_drive")
    else:
        times = data["time"]
        step = mode == "step"
        start, end, increment = (
            (0, BURN, 20e-6) if step else (BURN - PERIOD, BURN + 2 * PERIOD, 1e-6)
        )
        _require(
            len(times) > 100
            and start <= times[0] <= start + min(1e-6, increment) * 1.001
            and abs(times[-1] - end) < 1e-13
            and all(0 < b - a <= increment * 1.001 for a, b in itertools.pairwise(times)),
            "incomplete_trace",
        )
        if step:
            _require(
                times[0] < ONSET
                and all(
                    abs(v - HIGH * min(1, max(0, (t - ONSET) / 1e-9))) < 1e-7
                    for t, v in zip(times, source, strict=True)
                ),
                "step_drive",
            )
        else:
            for k in [0, 1]:
                lo, hi, mean = _period(times, source, BURN + k * PERIOD)
                _require(
                    abs(lo) < 1e-9 and abs(hi - HIGH) < 1e-9 and abs(mean - HIGH / 2) < 1e-5,
                    "pwm_drive",
                )
    rows = []
    for i in range(len(CASES)):
        row = {"corner": i}
        for node in PORTS:
            values = data[f"v({node}{i})"]
            if mode == "step":
                _require(abs(values[0]) <= 1e-9, "nonzero_start")
                row[node] = _step(times, values, dc[i][node] if dc else None)
            elif mode == "pwm":
                row[node] = [_period(times, values, BURN + k * PERIOD) for k in (0, 1)]
            else:
                row[node] = values[0]
        if mode == "fault":
            row["short_a"] = data[f"i(vshort{i})"][0]
            _require(abs(row["mon"]) < 1e-9, "fault_not_grounded")
        rows.append(row)
    return rows


def _numbers(*values):
    _require(all(type(v) in {float, int} and math.isfinite(v) for v in values), "observation_value")


def _settling(row, dc):
    first, lo, hi, end = (row[k] for k in ("initial", "low", "high", "final"))
    _numbers(first, lo, hi, end)
    _require(abs(first) <= 1e-9 and lo <= first <= hi and lo <= end <= hi, "step_envelope")
    if dc is None or dc <= 0:
        _require(len(row) == 4, "no_dc")
        return None
    lower, upper = 0.95 * dc, 1.05 * dc
    a, x = row["outside"]
    _numbers(a, x)
    _require(
        ONSET - 1e-12 <= a <= BURN + 1e-12 and lo <= x <= hi and not lower <= x <= upper,
        "step_outside",
    )
    if "inside" not in row:
        _require(len(row) == 5 and abs(a - BURN) < 1e-12 and x == end, "step_end")
        return None
    b, y = row["inside"]
    low, high = row["tail"]
    _numbers(b, y, low, high)
    _require(
        len(row) == 7
        and a < b <= BURN + 1e-12
        and b - a <= 20.02e-6
        and max(lo, lower) <= low <= y <= high <= min(hi, upper)
        and low <= end <= high,
        "step_tail",
    )
    boundary = lower if x < lower else upper
    return 1000 * (a + (b - a) * (boundary - x) / (y - x) - ONSET)


def _ripple(periods, dc):
    a, b = periods
    for lo, hi, mean in (a, b):
        _numbers(lo, hi, mean)
        _require(lo <= hi and lo - 1e-9 <= mean <= hi + 1e-9, "pwm_envelope")
    if dc is None or any(abs(x - y) > PWM_DRIFT for x, y in zip(a, b, strict=True)):
        return None
    # A very slow circuit can have two similar adjacent periods while the
    # output is still drifting. Linear DC response fixes the steady mean.
    if any(abs(row[2] - dc / 2) > MEAN_ERROR for row in periods):
        return None
    return 1000 * max(hi - lo for lo, hi, _ in periods)


def _measure(i, observations):
    data = {name: rows[i] for name, rows in observations.items()}
    metrics = dict.fromkeys(LIMITS)
    gates = dict.fromkeys(LIMITS)
    reasons = {}
    for phase, row in data.items():
        names = {*PORTS, "corner"} | ({"short_a"} if phase == "fault" else set())
        _require(
            type(row) is dict
            and row.keys() == names
            and type(row["corner"]) is int
            and row["corner"] == i,
            "probes",
        )
    if "fault" in data:
        fault = data["fault"]
        _numbers(*fault.values())
        _require(abs(fault["mon"]) <= 1e-9, "short_voltage")
        metrics["fault_ctrl_gain"] = fault["ctrl"] / HIGH
        metrics["fault_current_ma"] = abs(fault["short_a"]) / 1e-3
    for node in PORTS:
        dc = data.get("dc", {}).get(node)
        if "dc" in data:
            _numbers(dc)
            metrics[node + "_gain"] = dc / HIGH
        if "step" in data:
            step = data["step"][node]
            key = node + "_t95_ms"
            metrics[key] = _settling(step, dc)
            if metrics[key] is None and dc is not None:
                if dc > 0:
                    gates[key] = False
                    reasons[key] = "outside_band_at_end"
                else:
                    reasons[key] = "no_positive_dc"
            if node == "mon":
                metrics["mon_step_min_v"] = step["low"]
                metrics["mon_step_max_v"] = step["high"]
        if "pwm" in data:
            key = node + "_ripple_mv_pp"
            metrics[key] = _ripple(data["pwm"][node], dc)
            if metrics[key] is None and dc is not None:
                reasons[key] = "unsettled_pwm"
    for k, (lo, hi) in LIMITS.items():
        v = metrics[k]
        if v is not None:
            _numbers(v)
            gates[k] = (lo is None or v >= lo) and (hi is None or v <= hi)
            if not gates[k]:
                reasons[k] = "out_of_range"
        elif k not in reasons:
            reasons[k] = "missing_observation"
    rs, load, (rf, cf) = CASES[i]
    return dict(
        corner=i,
        source_ohm=rs,
        load_ohm=load,
        r_factor=rf,
        c_factor=cf,
        metrics=metrics,
        gates=gates,
        reasons=reasons,
    )


def _receipt(decks, version, observations, errors):
    _require(type(observations) is dict and type(errors) is dict, "envelope")
    if "engine" in errors:
        _require(
            not observations and len(errors) == 1 and (version is None or type(version) is str),
            "engine",
        )
    else:
        _require(
            version == SPICE
            and not observations.keys() & errors.keys()
            and observations.keys() | errors.keys() == set(MODES),
            "phase_count",
        )
    _require(
        all(type(v) is str and re.fullmatch(r"[A-Za-z0-9_]+", v) for v in errors.values()), "errors"
    )
    _require(
        all(type(rows) is list and len(rows) == len(CASES) for rows in observations.values()),
        "corner_count",
    )
    measurements = [_measure(i, observations) for i in range(len(CASES))] if observations else []
    gates = {}
    for k in LIMITS:
        results = [row["gates"][k] for row in measurements]
        gates[k] = False if False in results else True if results and all(results) else None
    failed = [k for k, v in gates.items() if v is False]
    unresolved = [k for k, v in gates.items() if v is None]
    status = "electrical_failure" if failed else "unresolved" if unresolved else "pass"
    return dict(
        schema="sns07.extension.passive.v1",
        ngspice=version,
        corners=len(CASES),
        deck_sha256={mode: _digest(deck) for mode, (deck, _) in decks.items()},
        windows=dict(
            step_onset_s=ONSET,
            step_end_s=BURN,
            pwm_start_s=BURN,
            pwm_end_s=BURN + 2 * PERIOD,
            pwm_period_s=PERIOD,
            adjacent_drift_v=PWM_DRIFT,
            pwm_mean_tolerance_v=MEAN_ERROR,
        ),
        limits={k: list(v) for k, v in LIMITS.items()},
        observations=observations,
        observations_sha256=_digest(_json(observations)),
        measurements=measurements,
        status=status,
        passed=None if status == "unresolved" else status == "pass",
        gates=gates,
        failed=failed,
        unresolved=unresolved,
        errors=errors,
    )


def _decks(parts):
    cells = _components(parts)
    return {mode: _deck(cells, mode) for mode in MODES}


def verify(parts, out: Path) -> dict:
    """Evaluate an independently validated circuit. Bad part inputs raise ValueError."""
    decks = _decks(parts)
    version = None
    observations, errors = {}, {}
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
            for mode, spec in decks.items():
                try:
                    data = _trace(exe, root / mode, spec)
                    observations[mode] = _observe(mode, data, observations.get("dc"))
                except _Invalid as exc:
                    errors[mode] = str(exc)
                except subprocess.TimeoutExpired:
                    errors[mode] = "ngspice_timeout"
                except (OSError, ValueError, ArithmeticError, StopIteration, IndexError) as exc:
                    errors[mode] = type(exc).__name__
            return _receipt(decks, version, observations, errors)
    except _Invalid as exc:
        reason = str(exc)
    except subprocess.TimeoutExpired:
        reason = "ngspice_timeout"
    except (OSError, ValueError, ArithmeticError) as exc:
        reason = type(exc).__name__
    return _receipt(decks, version, {}, {"engine": reason})


def audit(parts, report) -> dict:
    """Rebuild the deck commitments and reduce stored probes, without invoking ngspice."""
    decks = _decks(parts)
    try:
        rebuilt = _receipt(decks, report["ngspice"], report["observations"], report["errors"])
        _require(_json(report) == _json(rebuilt), "receipt_drift")
        return rebuilt
    except (KeyError, ValueError, TypeError, IndexError, ArithmeticError, _Invalid) as exc:
        raise ValueError("invalid extension simulation evidence") from exc
