"""A settled, switch-level witness for the synthetic inverting comparator.

The first transient exercises both directions of a staircase. The second moves
to either side of each threshold measured in the first. Neither netlist gets a
prediction or an expected sequence. This is a check of the specified finite
state model, not a transistor, timing or startup characterization.
"""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

SPICE = "44.2"
V_TOL = 2e-6
A_TOL = 2e-9
_BRACKET = 5e-7
_INPUTS = (0, 0.20, 0.50, 0.80, 0.50, 0.20)
_COLUMNS = "time v(dd) v(sense) v(state) v(out) v(ref) v(upper) v(lower) i(vmeter)"
_VOLTAGES = ("high_v", "low_v", "ref_high_v", "ref_low_v", "rise_v", "fall_v")
_DIVIDER = (82, 91, 100, 110, 120)
_FEEDBACK = (220, 270, 300, 330, 360, 390, 430, 470)
_PULLUP = (0, 2.2, 3.3, 4.7, 6.8, 8.2, 10, 12, 15, 18, 22, 33, 47, 68, 100)
_LOAD = (47, 68, 100, 150, 220)


def _ohms(values, tolerance=0.01):
    return [r * 1000 * scale for r in values for scale in (1 - tolerance, 1, 1 + tolerance)]


# Include the documented nominal example as well as the stress endpoints.
_GRID = {
    "v": (3.135, 3.3, 3.465),
    "rt": _ohms(_DIVIDER),
    "rb": _ohms(_DIVIDER),
    "rf": _ohms(_FEEDBACK),
    "ru": _ohms(_PULLUP),
    "rl": _ohms(_LOAD, 0.05),
    "rd": (50, 100, 200),
    "off": (0.0, 2e-7),
    "ib": (-2e-9, 0.0, 2e-9),
    "offset": (-0.008, 0.0, 0.008),
    "hyst": (0.002, 0.007, 0.017),
}


class _Fault(ValueError):
    pass


def _need(ok, code):
    if not ok:
        raise _Fault(code)


def _number(x):
    return type(x) in (float, int) and abs(x) < 1e12 and math.isfinite(x)


def _json(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _validate(cases):
    _need(type(cases) is list and 1 <= len(cases) <= 64, "case_count")
    for row in cases:
        _need(type(row) is dict and row.keys() == {"corner", "prediction"}, "fields")
        c = row["corner"]
        _need(type(c) is dict and c.keys() == {"part", *_GRID}, "corner")
        _need(type(c["part"]) is str and c["part"] in ("TLV7031DBVR", "TLV7041DBVR"), "part")
        for name, allowed in _GRID.items():
            _need(
                _number(c[name]) and any(math.isclose(c[name], x, rel_tol=1e-13) for x in allowed),
                "component",
            )
        _need(c["part"] == "TLV7041DBVR" or c["off"] == 0, "push_pull_leakage")
        p = row["prediction"]
        _need(
            type(p) is dict
            and p.keys() == {*_VOLTAGES, "sink_a", "steps"}
            and all(_number(p[k]) for k in (*_VOLTAGES, "sink_a"))
            and type(p["steps"]) is list
            and len(p["steps"]) == 5
            and all(type(s) is int and s in (0, 1) for s in p["steps"]),
            "prediction",
        )


def _levels(c):
    return [fraction * c["v"] for fraction in _INPUTS]


def _challenge(rise, fall):
    # Approach from the retained state, then cross by only half a microvolt.
    return [0, rise - _BRACKET, rise + _BRACKET, fall + _BRACKET, fall - _BRACKET]


def _deck(c, levels):
    """Select only numeric stimulus and component data for the circuit."""
    # A 100 us hold follows each 10 us ramp. Read the last two 10 us ticks.
    points = " ".join(
        f"{110 * i + dt}u {x:.17g}" for i, x in enumerate(levels) for dt in (0, 90, 100)
    )
    half = c["hyst"] / 2
    lines = [
        "Synthetic Schmitt comparator",
        ".options reltol=1e-9 abstol=1e-15 vntol=1e-12 method=gear maxord=2",
        f"Vdd dd 0 {c['v']:.17g}",
        "Cdec dd 0 100n",
        f"Vsense sense 0 PWL({points})",
        f"Rt dd ref {c['rt']:.17g}",
        f"Rb ref 0 {c['rb']:.17g}",
        f"Rf out ref {c['rf']:.17g}",
        f"Ibias ref 0 {c['ib']:.17g}",
        f"Rload out 0 {c['rl']:.17g}",
        "Cload out 0 20p",
        f"Voffset center ref {c['offset']:.17g}",
        f"Vrise upper center {half:.17g}",
        f"Vfall lower center {-half:.17g}",
        # State is a separate switch contact. A released pin is not a logic one.
        "Vone one 0 1",
        f".model memory sw(ron=1e-6 roff=1e17 vt=0 vh={half:.17g})",
        "Sstate one state center sense memory on",
        "Rstate state 0 1e4",
        f".model pull sw(ron={c['rd']:.17g} roff=1e17 vt=-0.5 vh=0)",
        "Slow out meter 0 state pull off",
        "Vmeter meter 0 0",
    ]
    if c["ru"]:
        lines.append(f"Rup dd out {c['ru']:.17g}")
    if c["part"] == "TLV7031DBVR":
        lines.extend(
            (
                f".model drive sw(ron={c['rd']:.17g} roff=1e17 vt=0.5 vh=0)",
                "Shigh dd out state 0 drive on",
            )
        )
    else:
        # V(state) is 1 V when released and 0 V while sinking.
        lines.append(f"Goff out 0 state 0 {c['off']:.17g}")
    vectors = _COLUMNS.split(" ", 1)[1]
    lines += [
        ".control",
        "set numdgt=16",
        "set wr_singlescale",
        "set wr_vecnames",
        "save " + vectors,
        f"tran 10u {110 * len(levels) - 10}u 0 2u",
        "wrdata trace.txt " + vectors,
        "quit",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n"


def _invoke(exe, folder, *args):
    proc = subprocess.run(
        [exe, "-n", *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
        timeout=15,
        env={
            "HOME": str(folder.resolve()),
            "PATH": os.defpath,
            "LC_ALL": "C",
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
    )
    _need(proc.returncode == 0, "ngspice_exit")
    text = proc.stdout.decode(errors="replace")
    _need(
        not re.search(
            r"(?im)^\s*(?:warning|fatal|error|aborted)\b|timestep too small|simulation interrupted|singular matrix|simulation\(s\) aborted",
            text,
        ),
        "ngspice_diagnostic",
    )
    return text


def _capture(exe, root, c, levels):
    with TemporaryDirectory(dir=root) as directory:
        folder = Path(directory)
        (folder / "bench.cir").write_text(_deck(c, levels), encoding="ascii")
        _invoke(exe, folder, "-b", "bench.cir")
        samples = []
        with (folder / "trace.txt").open(encoding="ascii") as stream:
            _need(stream.readline().split() == _COLUMNS.split(), "trace_header")
            # Read raw PWL breakpoints, never interpolate at a switch transition.
            marks = [(11 * i + tick) * 1e-5 for i in range(len(levels)) for tick in (9, 10)]
            prev = None
            for i, line in enumerate(stream):
                row = list(map(float, line.split()))
                _need(
                    i < 30000
                    and len(row) == 9
                    and all(map(_number, row))
                    and abs(row[1] - c["v"]) < 1e-9,
                    "trace_values",
                )
                t = row[0]
                _need(t == 0 if prev is None else 0 < t - prev <= 2.001e-6, "trace_time")
                prev = t
                if len(samples) < len(marks) and abs(t - marks[len(samples)]) < 1e-15:
                    samples.append(row)
            _need(len(samples) == len(marks) and abs(prev - marks[-1]) < 1e-15, "trace_size")
        return samples


def _sample(c, row, time, drive):
    """Independently test settled KCL and branch identity on the retained trace."""
    _need(type(row) is list and len(row) == 9 and all(map(_number, row)), "sample")
    t, v, sense, gate, out, ref, up, down, sink = row
    _need(
        abs(t - time) < 1e-15 and abs(v - c["v"]) < 1e-9 and abs(sense - drive) < 1e-9, "stimulus"
    )
    high = int(gate > 0.5)
    _need(abs(gate - high) < 1e-9, "state")
    _need(
        abs((up + down) / 2 - ref - c["offset"]) < 1e-9 and abs(up - down - c["hyst"]) < 1e-9,
        "threshold",
    )
    _need(
        abs((v - ref) / c["rt"] - ref / c["rb"] + (out - ref) / c["rf"] - c["ib"]) < 1e-12,
        "ref_kcl",
    )
    _need(abs(sink - (0 if high else out / c["rd"])) < 1e-11, "sink")
    net = (ref - out) / c["rf"] - out / c["rl"] - sink
    if c["ru"]:
        net += (v - out) / c["ru"]
    if high:
        net += (v - out) / c["rd"] if c["part"] == "TLV7031DBVR" else -c["off"]
    _need(abs(net) < 1e-11, "out_kcl")
    return high


def _read(c, rows, levels):
    _need(type(rows) is list and len(rows) == 2 * len(levels), "trace_count")
    states = []
    for i, level in enumerate(levels):
        a, b = rows[2 * i : 2 * i + 2]
        first = _sample(c, a, (11 * i + 9) * 1e-5, level)
        last = _sample(c, b, (11 * i + 10) * 1e-5, level)
        _need(
            first == last and max(abs(x - y) for x, y in zip(a[4:], b[4:], strict=True)) < 2e-8,
            "unsettled",
        )
        states.append(last)
    return states


def _read_steps(c, rows):
    levels = _levels(c)
    states = _read(c, rows, levels)
    # At these extremes 0 V guarantees release and 0.8 VDD forces sinking.
    _need(states[0] == 1 and states[3] == 0, "excitation")
    high, low = rows[1], rows[7]
    rise, fall = high[6], low[7]
    _need(0 < fall < rise < c["v"], "threshold_order")
    # The comparator retains its previous state at equality. Decline to infer a
    # strict crossing if the measured level is indistinguishable from a threshold.
    previous = 1
    for signal, actual in zip(levels, states, strict=True):
        _need(abs(signal - (rise if previous else fall)) > 1e-10, "ambiguous_threshold")
        expected = int(signal <= rise) if previous else int(signal < fall)
        _need(actual == expected, "history")
        previous = actual
    return dict(
        high_v=high[4],
        low_v=low[4],
        ref_high_v=high[5],
        ref_low_v=low[5],
        sink_a=low[8],
        rise_v=rise,
        fall_v=fall,
        steps=states[1:],
    )


def _measure(case, raw):
    c, p = case["corner"], case["prediction"]
    _need(type(raw) is dict and raw.keys() == {"steps", "bracket"}, "observation")
    values = _read_steps(c, raw["steps"])
    levels = _challenge(values["rise_v"], values["fall_v"])
    states = _read(c, raw["bracket"], levels)
    _need(states == [1, 1, 0, 0, 1], "bracket")
    for rows in raw.values():
        for point in rows:
            base = raw["steps"][1 if point[3] > 0.5 else 7]
            _need(
                max(abs(x - y) for x, y in zip(point[4:], base[4:], strict=True)) < 2e-8,
                "steady_state",
            )
    delta = {k: abs(values[k] - p[k]) for k in _VOLTAGES}
    sink_delta = abs(values["sink_a"] - p["sink_a"])
    differences = [k for k, x in delta.items() if x > V_TOL]
    if sink_delta > A_TOL:
        differences.append("sink_a")
    if values["steps"] != p["steps"]:
        differences.append("steps")
    return dict(
        values=values,
        step_v=[r[4] for r in raw["steps"][3::2]],
        rise_bracket_v=[raw["bracket"][i][2] for i in (3, 5)],
        fall_bracket_v=[raw["bracket"][i][2] for i in (9, 7)],
        max_abs_error_v=max(delta.values()),
        max_abs_error_a=sink_delta,
        disagreement=differences,
    ), dict(steps=_sha(_deck(c, _levels(c))), bracket=_sha(_deck(c, levels)))


_RUN_ERRORS = {"ngspice_exit", "ngspice_timeout", "ngspice_diagnostic", "engine_io", "numeric"}
_TRACE_ERRORS = {
    "trace_header",
    "trace_values",
    "trace_time",
    "trace_size",
    "trace_count",
    "sample",
    "stimulus",
    "state",
    "threshold",
    "ref_kcl",
    "sink",
    "out_kcl",
    "unsettled",
}
_ERRORS = {
    "engine": _RUN_ERRORS | {"ngspice_missing", "ngspice_version"},
    "stairs": _RUN_ERRORS
    | _TRACE_ERRORS
    | {"excitation", "threshold_order", "ambiguous_threshold", "history"},
    "bracket": _RUN_ERRORS | _TRACE_ERRORS | {"bracket", "steady_state"},
}


def _receipt(cases, version, observations, errors):
    _need(type(observations) is list and type(errors) is dict, "receipt")
    _need(
        version is None
        or type(version) is str
        and len(version) <= 32
        and re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version),
        "version",
    )
    if errors:
        _need(len(errors) == 1 and len(observations) < len(cases), "partial")
        stage, code = next(iter(errors.items()))
        _need(stage in _ERRORS and type(code) is str and code in _ERRORS[stage], "error")
        if stage == "engine":
            _need(not observations and version != SPICE, "engine")
            _need(version is None or code == "ngspice_version", "wrong_engine")
        else:
            _need(version == SPICE, "engine")
    else:
        _need(version == SPICE and len(observations) == len(cases), "coverage")
    measurements = []
    decks = []
    disputes = []
    for i, raw in enumerate(observations):
        measured, deck = _measure(cases[i], raw)
        measurements.append(measured)
        decks.append(deck)
        if measured["disagreement"]:
            disputes.append(i)
    return dict(
        schema="comparator.schmitt.v1",
        ngspice=version,
        case_count=len(cases),
        status="unresolved" if errors else "disagreement" if disputes else "confirmed",
        columns=_COLUMNS.split(),
        cases_sha256=_sha(_json(cases)),
        deck_sha256=decks,
        observations=observations,
        observations_sha256=_sha(_json(observations)),
        measurements=measurements,
        errors=errors,
        disagreements=disputes,
        absolute_tolerance_v=V_TOL,
        absolute_tolerance_a=A_TOL,
        max_abs_error_v=max((m["max_abs_error_v"] for m in measurements), default=None),
        max_abs_error_a=max((m["max_abs_error_a"] for m in measurements), default=None),
    )


def run(cases, root: Path) -> dict:
    """Run isolated transient witnesses in order, including duplicate requests."""
    _validate(cases)
    observations = []
    stage = "engine"
    version = None
    try:
        exe = shutil.which("ngspice")
        _need(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        root = Path(root)
        root.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=root) as tmp:
            text = _invoke(exe, Path(tmp), "--version")
            match = re.search(r"\bngspice-([0-9]+(?:\.[0-9]+)*)\b", text)
            version = match[1] if match and len(match[1]) <= 32 else None
            _need(version == SPICE, "ngspice_version")
            for case in cases:
                c = case["corner"]
                stage = "stairs"
                rows = _capture(exe, tmp, c, _levels(c))
                measured = _read_steps(c, rows)
                stage = "bracket"
                check = _capture(exe, tmp, c, _challenge(measured["rise_v"], measured["fall_v"]))
                raw = dict(steps=rows, bracket=check)
                _measure(case, raw)
                observations.append(raw)
        return _receipt(cases, version, observations, {})
    except _Fault as exc:
        code = str(exc)
    except subprocess.TimeoutExpired:
        code = "ngspice_timeout"
    except OSError:
        code = "engine_io"
    except (ValueError, ArithmeticError):
        code = "numeric"
    return _receipt(cases, version, observations[: len(cases) - 1], {stage: code})


def audit(cases, result) -> bool:
    """Recheck every retained observation and recompute the comparisons offline."""
    try:
        _validate(cases)
        rebuilt = _receipt(cases, result["ngspice"], result["observations"], result["errors"])
        return _json(result) == _json(rebuilt)
    except (
        TypeError,
        ValueError,
        IndexError,
        KeyError,
        ArithmeticError,
        AttributeError,
        RecursionError,
    ):
        return False
