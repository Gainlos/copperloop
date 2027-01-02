"""Independent ngspice switch-level witness for a synthetic dual GPIO front end.

Run only in the isolated engine. The deck uses physical fields, stimulus and
schedule, never a predicted node voltage. All recorded times and voltages use SI.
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

from copperloop.multiplex import limits

SPICE = "44.2"
TOLERANCE = 2e-6  # fraction of actual VDD, separately at P and H
_ZERO = 2e-9  # Release precharge first, then change the driver pair.
_RAMP = 2e-13
_MAX_STEP = 20e-9
_HEAD = "time v(sentry) v(da) v(db) v(previous) v(reset) v(track) v(p) v(h)"
_LIMITS = dict(hold_pf=100, ron_k=10, wait_us=150, window_us=100, gap_us=50, reads=2)
_PHYSICAL = {
    "id",
    "shape",
    "driver_k",
    "legacy_k",
    "a_k",
    "b_k",
    "x_k",
    "adc_k",
    "c_pf",
    "adc_pf",
    "extra_pf",
    "supply_v",
    "sample_us",
    "pulse_us",
    "dc",
    "baseline",
    "clamp",
    "tau_us",
    "glitch",
    "settle",
}


class _Fault(ValueError):
    pass


def _need(ok, code):
    if not ok:
        raise _Fault(code)


def _number(x):
    return type(x) in (int, float) and abs(x) < 1e15 and math.isfinite(x)


def _vector(v, n):
    return type(v) is list and len(v) == n and all(map(_number, v))


def _table(obj, n):
    return (
        type(obj) is dict
        and obj.keys() == set(limits.ORDER)
        and all(_vector(v, n) for v in obj.values())
    )


def _validate(c):
    _need(
        type(c) is dict and c.keys() == {"corner", "before", "after", "pre", "schedule", "samples"},
        "case",
    )
    _need(
        all(type(c[k]) is str and c[k] in limits.ORDER for k in ("before", "after"))
        and type(c["pre"]) is int
        and c["pre"] in (0, 1),
        "stimulus",
    )
    s = c["schedule"]
    _need(
        type(s) is dict
        and s.keys() == _LIMITS.keys()
        and all(type(s[k]) is int and 1 <= s[k] <= v for k, v in _LIMITS.items()),
        "schedule",
    )
    samples = c["samples"]
    _need(
        type(samples) is list
        and len(samples) == s["reads"]
        and all(_vector(v, 2) for v in samples),
        "predictions",
    )
    p = c["corner"]
    _need(type(p) is dict and p.keys() == _PHYSICAL, "corner")
    _need(
        type(p["id"]) is str and re.fullmatch("c[0-9]{4}", p["id"]) and int(p["id"][1:]) < 2048,
        "corner_id",
    )
    bits = [int(b) for b in f"{int(p['id'][1:]):011b}"]
    _need(
        type(p["shape"]) is str
        and p["shape"] in limits.SHAPES
        and _vector(p["driver_k"], 2)
        and _vector(p["legacy_k"], 2)
        and all(
            _number(p[k])
            for k in _PHYSICAL - {"id", "shape", "driver_k", "legacy_k", "dc", "baseline", "clamp"}
        ),
        "component",
    )
    _need(
        p["extra_pf"] >= 0
        and p["supply_v"] == limits.SUPPLY_V[bits[10]]
        and any(
            p["driver_k"] == [profile.driver[i] for i in bits[:2]]
            and p["legacy_k"] == [profile.legacy_k[i] for i in bits[2:4]]
            and p["adc_k"] == profile.adc_k[bits[7]]
            and p["adc_pf"] == profile.adc_pf[bits[9]]
            and p["sample_us"] == profile.sample_us
            and p["pulse_us"] == profile.pulse_us
            for profile in limits.PROFILES
        ),
        "fixture",
    )
    for key, bit in zip(("a_k", "b_k", "x_k", "c_pf"), (*bits[4:7], bits[8]), strict=True):
        grid, scales = (
            (limits.CAPS, limits.CAP_SCALE)
            if key == "c_pf"
            else (limits.RESISTORS, limits.RES_SCALE)
        )
        _need(any(abs(r * scales[bit] - p[key]) < 1e-9 for r in grid), "nominal_part")
    _need(
        _table(p["dc"], 3)
        and _table(p["baseline"], 2)
        and type(p["clamp"]) is dict
        and p["clamp"].keys() == {"0", "1"}
        and all(_table(v, 3) for v in p["clamp"].values()),
        "corner_tables",
    )


def _events(case):
    """Breakpoints at both ends of each gate ramp; sample before opening."""
    s = case["schedule"]
    events = [
        (0.0, "op", case["before"], 1, 0),
        (_ZERO / 2, "release", case["before"], 1, 0),
        (_ZERO / 2 + _RAMP, "floating", case["before"], 0, 0),
        (_ZERO - _RAMP / 2, "start", case["before"], 0, 0),
        (_ZERO + _RAMP / 2, "step", case["after"], 0, 0),
    ]
    for i in range(s["reads"]):
        begin = s["wait_us"] + i * (s["window_us"] + s["gap_us"])
        a = _ZERO + begin * 1e-6
        b = _ZERO + (begin + s["window_us"]) * 1e-6
        events.extend(
            [
                (a - _RAMP / 2, "wait", case["after"], 0, 0),
                (a + _RAMP / 2, "track", case["after"], 0, 1),
                (b, "read", case["after"], 0, 1),
                (b + _RAMP, "hold", case["after"], 0, 0),
            ]
        )
    events.append((b + 1e-9, "done", case["after"], 0, 0))
    return events


def _deck(case):
    """A DC operating point sets both capacitors. No UIC, .ic or fitted sources."""
    p = case["corner"]
    s = case["schedule"]
    rail = p["supply_v"]
    marks = _events(case)
    mix = "m" if p["shape"] == "isolated" else "p"
    end = "p" if mix == "m" else "0"
    lines = [
        "Switched ADC front end",
        ".options reltol=1e-9 abstol=1e-15 vntol=1e-12 trtol=1 chgtol=1e-12 method=trap maxord=2",
        "Vsentry sentry 0 1",
        "Rsentry sentry 0 1meg",
        f"Vprevious previous 0 {case['pre'] * rail:.17g}",
        ".model precharge sw(ron=100 roff=1e18 vt=0.5 vh=0)",
        f".model acquire sw(ron={s['ron_k'] * 1000} roff=1e18 vt=0.5 vh=0)",
        "Spre h previous reset 0 precharge on",
        "Sadc h p track 0 acquire off",
        f"Chold h 0 {s['hold_pf']}p",
    ]
    for name, values in (
        ("da", [int(e[2][0]) * rail for e in marks]),
        ("db", [int(e[2][1]) * rail for e in marks]),
        ("reset", [e[3] for e in marks]),
        ("track", [e[4] for e in marks]),
    ):
        points = " ".join(f"{e[0]:.17g} {v:.17g}" for e, v in zip(marks, values, strict=True))
        lines.append(f"V{name} {name} 0 PWL({points})")
    for i, node in enumerate("ab"):
        lines += [
            f"Rd{node} d{node} {node} {p['driver_k'][i] * 1000:.17g}",
            f"Rl{node} {node} 0 {p['legacy_k'][i] * 1000:.17g}",
            f"Rmix{node} {node} {mix} {p[node + '_k'] * 1000:.17g}",
        ]
    lines += [
        f"Rx {mix} {end} {p['x_k'] * 1000:.17g}",
        f"Radc p 0 {p['adc_k'] * 1000:.17g}",
        f"Cpart p 0 {p['c_pf']:.17g}p",
        f"Cinput p 0 {p['adc_pf']:.17g}p",
    ]
    if p["extra_pf"]:
        lines.append(f"Cfixture p 0 {p['extra_pf']:.17g}p")
    vectors = _HEAD.split(" ", 1)[1]
    lines += [
        ".control",
        "set wr_singlescale",
        "set wr_vecnames",
        "set numdgt=16",
        "save " + vectors,
        f"tran {_MAX_STEP:.17g} {marks[-1][0]:.17g} 0 {_MAX_STEP:.17g}",
        "wrdata trace.txt " + vectors,
        "quit",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n"


def _initial(case):
    """Independent Thevenin check on the simulator's pre-step operating point."""
    c = case["corner"]
    conductance = current = 0.0
    for i, key in enumerate(("a_k", "b_k")):
        d, r = c["driver_k"][i], c["legacy_k"][i]
        g = 1 / (c[key] + d * r / (d + r))
        current += int(case["before"][i]) * g * r / (d + r)
        conductance += g
    x, z = c["x_k"], c["adc_k"]
    if c["shape"] == "shunt":
        return current / (conductance + 1 / x + 1 / z)
    return current / (conductance + 1 / (x + z)) * z / (x + z)


def _read(path, case):
    events = _events(case)
    points = []
    previous = None
    with path.open(encoding="ascii") as stream:
        _need(stream.readline().split() == _HEAD.split(), "trace_header")
        for n, line in enumerate(stream, 1):
            row = [float(x) for x in line.split()]
            _need(n <= 60000 and _vector(row, 9) and abs(row[1] - 1) < 1e-10, "trace_values")
            t = row[0]
            _need(
                t == 0 if previous is None else 0 < t - previous <= _MAX_STEP * 1.001, "trace_step"
            )
            previous = t
            if len(points) < len(events) and abs(t - events[len(points)][0]) < 1e-17:
                points.append(row)
    _need(len(points) == len(events) and abs(previous - events[-1][0]) < 1e-17, "trace_window")
    return points


def _compare(case, points):
    events = _events(case)
    rail = case["corner"]["supply_v"]
    initial = _initial(case)
    held = case["pre"]
    samples = []
    _need(type(points) is list and len(points) == len(events), "trace_count")
    for row, (t, label, state, reset, track) in zip(points, events, strict=True):
        _need(_vector(row, 9) and abs(row[0] - t) < 1e-17, "trace_time")
        expected = (1, int(state[0]) * rail, int(state[1]) * rail, case["pre"] * rail, reset, track)
        _need(all(abs(x - y) < 2e-6 for x, y in zip(row[1:7], expected, strict=True)), "wave_drive")
        p, h = (v / rail for v in row[-2:])
        _need(min(p, h) > -1e-5 and max(p, h) < 1 + 1e-5, "passive_voltage")
        if label in ("op", "release", "floating", "start", "step"):
            _need(abs(p - initial) < 2e-6 and abs(h - held) < 2e-7, "initial_charge")
        if label in ("hold", "wait", "done"):
            _need(abs(h - held) < 2e-6, "hold_drift")
        if label == "read":
            held = h
            samples.append([p, h])
    errors = [
        [abs(u - v) for u, v in zip(observed, reference, strict=True)]
        for observed, reference in zip(samples, case["samples"], strict=True)
    ]
    return dict(
        corner=case["corner"]["id"],
        samples=samples,
        absolute_error=errors,
        max_abs_error=max(max(pair) for pair in errors),
    )


def _invoke(exe, folder, *args):
    proc = subprocess.run(
        [exe, "-n", *args],
        cwd=folder,
        env=dict(
            HOME=str(folder.resolve()),
            LC_ALL="C",
            PATH=os.defpath,
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
        ),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=45,
        check=False,
    )
    text = proc.stdout.decode(errors="replace")
    _need(proc.returncode == 0, "ngspice_exit")
    _need(
        not re.search(
            r"(?im)^\s*(?:fatal|error|warning|aborted)\b|timestep too small|simulation.*aborted",
            text,
        ),
        "ngspice_diagnostic",
    )
    return text


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _decks(cases):
    _need(type(cases) is list and cases, "cases")
    for c in cases:
        _validate(c)
    return [_deck(c) for c in cases]


def _receipt(cases, decks, version, observations, errors):
    _need(type(observations) is list and type(errors) is dict, "record")
    if errors:
        _need(len(errors) == 1 and len(observations) < len(cases), "partial")
        phase, code = next(iter(errors.items()))
        _need(
            phase in ("engine", "tran")
            and type(code) is str
            and re.fullmatch("[a-zA-Z0-9_]{1,64}", code),
            "phase",
        )
        _need(
            (phase == "engine" and not observations and (version is None or type(version) is str))
            or (phase == "tran" and version == SPICE),
            "partial_version",
        )
    else:
        _need(len(observations) == len(cases) and version == SPICE, "coverage")
    measurements = [_compare(cases[i], rows) for i, rows in enumerate(observations)]
    disputed = [i for i, m in enumerate(measurements) if m["max_abs_error"] > TOLERANCE]
    return dict(
        schema="multiplex.switch.v1",
        ngspice=version,
        status="unresolved" if errors else "disagreement" if disputed else "confirmed",
        case_count=len(cases),
        cases_sha256=_sha(_json(cases)),
        deck_sha256=list(map(_sha, decks)),
        columns=_HEAD.split(),
        observations=observations,
        observations_sha256=_sha(_json(observations)),
        absolute_tolerance=TOLERANCE,
        measurements=measurements,
        max_abs_error=max((m["max_abs_error"] for m in measurements), default=None),
        disagreements=disputed,
        errors=errors,
    )


def run(cases, root: Path) -> dict:
    """Run in a caller-isolated, disposable work directory. Preserve repeated cases."""
    decks = _decks(cases)
    observations = []
    phase = "engine"
    version = None
    try:
        exe = shutil.which("ngspice")
        _need(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            text = _invoke(exe, Path(tmp), "--version")
            match = re.search(r"\bngspice-([0-9]+(?:\.[0-9]+)*)\b", text)
            version = match[1] if match else None
            _need(version == SPICE, "ngspice_version")
            phase = "tran"
            for case, deck in zip(cases, decks, strict=True):
                with TemporaryDirectory(dir=tmp) as run_folder:
                    folder = Path(run_folder)
                    (folder / "bench.cir").write_text(deck, encoding="ascii")
                    _invoke(exe, folder, "-b", "bench.cir")
                    rows = _read(folder / "trace.txt", case)
                    _compare(case, rows)
                observations.append(rows)
        return _receipt(cases, decks, version, observations, {})
    except _Fault as exc:
        code = str(exc)
    except subprocess.TimeoutExpired:
        code = "ngspice_timeout"
    except (OSError, ArithmeticError, ValueError) as exc:
        code = type(exc).__name__
    # A final temporary-directory cleanup failure must never certify the run.
    return _receipt(cases, decks, version, observations[: len(cases) - 1], {phase: code})


def audit(cases, result) -> bool:
    """Check the retained SI samples, recompute every discrepancy, and re-bind the stimuli."""
    try:
        rebuilt = _receipt(
            cases, _decks(cases), result["ngspice"], result["observations"], result["errors"]
        )
        return _json(result) == _json(rebuilt)
    except (
        ValueError,
        TypeError,
        ArithmeticError,
        IndexError,
        KeyError,
        AttributeError,
        RecursionError,
    ):
        return False
