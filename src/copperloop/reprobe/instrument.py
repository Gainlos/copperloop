"""Independent ngspice cross-check for a loaded port with a switched sampling capacitor.

One isolated, normalized (VDD = 1 V) channel per transient. Predictions never
initialize a capacitor or source. Only the listed trials and read instants are
checked, not the selection of extrema or the design's fitness.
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
TOLERANCE = 2e-6
_ZERO = 2e-9  # Release H before stepping L. Case times start at this edge.
_RAMP = 2e-13
_MAX_STEP = 20e-9
_COLUMNS = "time v(rail) v(driver) v(previous) v(reset) v(track) v(l) v(p) v(h)"
_FIELDS = {
    "kind",
    "after",
    "pre",
    "schedule",
    "samples",
    "line_k",
    "driver_k",
    "series_k",
    "shunt_k",
    "load_k",
    "line_pf",
    "pad_pf",
}
_BOUNDS = {
    "wait_ns": (1000, 200000),
    "window_ns": (1000, 200000),
    "gap_ns": (1000, 200000),
    "reads": (1, 2),
    "ron_k": (1, 10),
    "hold_pf": (1, 100),
}
# Public v45 fixture, duplicated to keep the witness independent of the solver.
_GRID = (100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800, 2200)
_PARTS = tuple(r * scale for r in _GRID for scale in (0.99, 1.01))
_FIXTURES = {
    "cc": ((4.845, 5.355), (10, 22, 56), (2000, 10000), (10, 50)),
    "pull": ((9.5, 10.5), (0.02, 0.08), (1000, 4700), (10, 40)),
}


class _Fault(ValueError):
    pass


def _need(ok, code):
    if not ok:
        raise _Fault(code)


def _number(x):
    return type(x) in (int, float) and abs(x) <= 1e12 and math.isfinite(x)


def _vector(row, n):
    return type(row) is list and len(row) == n and all(map(_number, row))


def _endpoint(x, options):
    # Allow roundoff from multiplication of two JSON numbers.
    return _number(x) and any(abs(x - y) <= 4 * math.ulp(float(y)) for y in options)


def _validate(c):
    _need(type(c) is dict and c.keys() == _FIELDS, "case")
    _need(
        type(c["kind"]) is str
        and c["kind"] in _FIXTURES
        and type(c["after"]) is str
        and c["after"] in ("low", "high")
        and type(c["pre"]) is int
        and c["pre"] in (0, 1),
        "stimulus",
    )
    lines, drivers, loads, pads = _FIXTURES[c["kind"]]
    _need(
        _endpoint(c["line_k"], lines)
        and _endpoint(c["driver_k"], drivers)
        and _endpoint(c["series_k"], _PARTS)
        and _endpoint(c["shunt_k"], _PARTS)
        and _endpoint(c["load_k"], loads)
        and _endpoint(c["line_pf"], (10, 50))
        and _endpoint(c["pad_pf"], pads),
        "component",
    )
    s = c["schedule"]
    _need(
        type(s) is dict
        and s.keys() == _BOUNDS.keys()
        and all(type(s[k]) is int and a <= s[k] <= b for k, (a, b) in _BOUNDS.items()),
        "schedule",
    )
    samples = c["samples"]
    _need(
        type(samples) is list
        and len(samples) == s["reads"]
        and all(_vector(v, 3) for v in samples),
        "samples",
    )


def _events(case):
    """Control breakpoints (s, event, driver connected, precharge, track)."""
    s = case["schedule"]
    active = int((case["kind"] == "cc") == (case["after"] == "high"))
    marks = [
        (0.0, "op", 1 - active, 1, 0),
        (_ZERO / 2, "release", 1 - active, 1, 0),
        (_ZERO / 2 + _RAMP, "floating", 1 - active, 0, 0),
        (_ZERO - _RAMP / 2, "start", 1 - active, 0, 0),
        (_ZERO + _RAMP / 2, "step", active, 0, 0),
    ]
    for i in range(s["reads"]):
        start = s["wait_ns"] + i * (s["window_ns"] + s["gap_ns"])
        a = _ZERO + start * 1e-9
        b = _ZERO + (start + s["window_ns"]) * 1e-9
        marks.extend(
            [
                (a - _RAMP / 2, "wait", active, 0, 0),
                (a + _RAMP / 2, "track", active, 0, 1),
                (b, "read", active, 0, 1),
                (b + _RAMP, "hold", active, 0, 0),
            ]
        )
    marks.append((b + 1e-9, "done", active, 0, 0))
    return marks


def _deck(c):
    """Only the actual parts, preceding channel level and externally timed gates."""
    bias, source = ("0", "rail") if c["kind"] == "cc" else ("rail", "0")
    s = c["schedule"]
    marks = _events(c)
    # Driver resistance is the switch Ron itself (including the 20-ohm sink).
    # Even at 1 pF, 1e18 ohm isolation gives <2 nV drift over the longest trial.
    lines = [
        "Independent loaded-port sampler",
        ".options reltol=1e-11 abstol=1e-15 vntol=1e-12 trtol=1 chgtol=1e-12 method=trap maxord=2",
        "Vrail rail 0 1",
        f"Vprevious previous 0 {c['pre']}",
        f"Rline l {bias} {1000 * c['line_k']:.17g}",
        f"Rseries l p {1000 * c['series_k']:.17g}",
        f"Rshunt p 0 {1000 * c['shunt_k']:.17g}",
        f"Rload p 0 {1000 * c['load_k']:.17g}",
        f"Cline l 0 {c['line_pf']:.17g}p",
        f"Cpad p 0 {c['pad_pf']:.17g}p",
        f"Chold h 0 {s['hold_pf']}p",
        f".model drive sw(ron={1000 * c['driver_k']:.17g} roff=1e18 vt=0.5 vh=0)",
        ".model charge sw(ron=100 roff=1e18 vt=0.5 vh=0)",
        f".model acquire sw(ron={1000 * s['ron_k']} roff=1e18 vt=0.5 vh=0)",
        f"Sdrive l {source} driver 0 drive {'on' if marks[0][2] else 'off'}",
        "Spre h previous reset 0 charge on",
        "Sread h p track 0 acquire off",
    ]
    for i, gate in enumerate(("driver", "reset", "track"), 2):
        points = " ".join(f"{m[0]:.17g} {m[i]}" for m in marks)
        lines.append(f"V{gate} {gate} 0 PWL({points})")
    names = _COLUMNS.split(" ", 1)[1]
    lines.extend(
        [
            ".control",
            "set wr_singlescale",
            "set wr_vecnames",
            "set numdgt=16",
            "save " + names,
            f"tran {_MAX_STEP:.17g} {marks[-1][0]:.17g} 0 {_MAX_STEP:.17g}",
            "wrdata trace.txt " + names,
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n"


def _read(path, case):
    """Require real solver points at every requested instant, no interpolation."""
    marks = _events(case)
    points = []
    last = None
    with path.open(encoding="ascii") as fp:
        _need(fp.readline().split() == _COLUMNS.split(), "trace_header")
        for n, text in enumerate(fp, 1):
            row = [float(v) for v in text.split()]
            _need(n <= 100000 and _vector(row, 9) and abs(row[1] - 1) < 1e-10, "trace_values")
            t = row[0]
            _need(t == 0 if last is None else 0 < t - last <= _MAX_STEP * 1.001, "trace_step")
            last = t
            if len(points) < len(marks) and abs(t - marks[len(points)][0]) < 1e-17:
                points.append(row)
    _need(len(points) == len(marks) and abs(last - marks[-1][0]) < 1e-17, "trace_window")
    return points


def _initial(case):
    """Independent DC divider check. This result never enters the netlist."""
    cc = case["kind"] == "cc"
    active = cc == (case["after"] == "low")
    pad = 1 / (1 / case["shunt_k"] + 1 / case["load_k"])
    gd = int(active) / case["driver_k"]
    gb = 1 / case["line_k"]
    line = (gd if cc else gb) / (gd + gb + 1 / (case["series_k"] + pad))
    return line, line * pad / (case["series_k"] + pad)


def _compare(case, rows):
    marks = _events(case)
    _need(type(rows) is list and len(rows) == len(marks), "trace_count")
    line0, pad0 = _initial(case)
    # A passive branch can have at most one volt across it. Bound jumps
    # across gate edges from the total incident conductance and capacitance.
    schedule = case["schedule"]
    gs = 1 / case["series_k"]
    ga = 1 / schedule["ron_k"]
    rates = (
        (gs + 1 / case["line_k"] + 1 / case["driver_k"]) / case["line_pf"],
        (gs + ga + 1 / case["shunt_k"] + 1 / case["load_k"]) / case["pad_pf"],
        ga / schedule["hold_pf"],
    )
    previous = None
    held = case["pre"]
    samples = []
    for row, (when, name, driver, reset, track) in zip(rows, marks, strict=True):
        _need(_vector(row, 9) and abs(row[0] - when) < 1e-17, "trace_time")
        expected = (1, driver, case["pre"], reset, track)
        _need(all(abs(a - b) < 2e-6 for a, b in zip(row[1:6], expected, strict=True)), "controls")
        line, pad, hold = row[-3:]
        _need(min(row[-3:]) >= -1e-6 and max(row[-3:]) <= 1 + 1e-6, "passive_voltage")
        if name in ("op", "release", "floating", "start"):
            _need(max(abs(line - line0), abs(pad - pad0)) < 2e-7, "initial_equilibrium")
        if name in ("step", "track", "hold"):
            for before, after, rate in zip(previous[-3:], row[-3:], rates, strict=True):
                _need(abs(after - before) <= rate * _RAMP * 1e9 + 2e-6, "edge_jump")
        previous = row
        if not track:
            _need(abs(hold - held) < 2e-6, "hold_drift")
        if name == "read":
            held = hold
            samples.append([line, pad, hold])
    errors = [
        [abs(x - y) for x, y in zip(actual, predicted, strict=True)]
        for actual, predicted in zip(samples, case["samples"], strict=True)
    ]
    return dict(samples=samples, absolute_error=errors, max_abs_error=max(map(max, errors)))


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
    _need(proc.returncode == 0, "ngspice_exit")
    text = proc.stdout.decode(errors="replace")
    _need(
        not re.search(
            r"(?im)^\s*(?:fatal|error|warning|aborted)\b|timestep too small|simulation.*aborted",
            text,
        ),
        "ngspice_diagnostic",
    )
    return text


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _decks(cases):
    _need(type(cases) is list and 1 <= len(cases) <= 32, "case_count")
    for c in cases:
        _validate(c)
    return [_deck(c) for c in cases]


def _receipt(cases, decks, version, observations, errors):
    _need(type(observations) is list and type(errors) is dict, "record")
    _need(
        version is None or type(version) is str and re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version),
        "version",
    )
    if errors:
        _need(len(errors) == 1 and len(observations) < len(cases), "partial")
        phase, code = next(iter(errors.items()))
        _need(type(code) is str and re.fullmatch(r"[a-zA-Z0-9_]{1,64}", code), "code")
        _need(
            (phase == "engine" and not observations and version != SPICE)
            or (phase == "tran" and version == SPICE),
            "phase",
        )
    else:
        _need(version == SPICE and len(observations) == len(cases), "coverage")
    measurements = [_compare(cases[i], rows) for i, rows in enumerate(observations)]
    disputed = [i for i, m in enumerate(measurements) if m["max_abs_error"] > TOLERANCE]
    return dict(
        schema="transferlab.instrument.v1",
        status="unresolved" if errors else "disagreement" if disputed else "confirmed",
        ngspice=version,
        case_count=len(cases),
        cases_sha256=_sha(_json(cases)),
        deck_sha256=list(map(_sha, decks)),
        columns=_COLUMNS.split(),
        observations=observations,
        observations_sha256=_sha(_json(observations)),
        absolute_tolerance=TOLERANCE,
        measurements=measurements,
        max_abs_error=max((m["max_abs_error"] for m in measurements), default=None),
        disagreements=disputed,
        errors=errors,
    )


def run(cases: list, root: Path) -> dict:
    """Run in a caller-isolated directory. Repeated cases get independent solves."""
    decks = _decks(cases)
    phase = "engine"
    version = None
    observations = []
    try:
        exe = shutil.which("ngspice")
        _need(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            text = _invoke(exe, Path(tmp), "--version")
            match = re.search(r"(?<!\S)ngspice-([0-9]+(?:\.[0-9]+)*)(?=\s|$)", text)
            version = match[1] if match else None
            _need(version == SPICE, "ngspice_version")
            phase = "tran"
            for c, deck in zip(cases, decks, strict=True):
                with TemporaryDirectory(dir=tmp) as run_dir:
                    folder = Path(run_dir)
                    (folder / "bench.cir").write_text(deck, encoding="ascii")
                    _invoke(exe, folder, "-b", "bench.cir")
                    rows = _read(folder / "trace.txt", c)
                    _compare(c, rows)
                observations.append(rows)
        return _receipt(cases, decks, version, observations, {})
    except _Fault as exc:
        code = str(exc)
    except subprocess.TimeoutExpired:
        code = "ngspice_timeout"
    except (ArithmeticError, OSError, ValueError) as exc:
        code = type(exc).__name__
    # Never certify a batch if the final cleanup failed.
    return _receipt(cases, decks, version, observations[: len(cases) - 1], {phase: code})


def audit(cases, result) -> bool:
    """Recompute the reduction from retained SI rows. Provenance requires a rerun."""
    try:
        rebuilt = _receipt(
            cases, _decks(cases), result["ngspice"], result["observations"], result["errors"]
        )
        return _json(result) == _json(rebuilt)
    except (ValueError, TypeError, ArithmeticError, IndexError, KeyError, RecursionError):
        return False
