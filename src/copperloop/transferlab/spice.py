"""Independent ngspice cross-check of selected transfer fixture observations.

Only the stimulus, component values and requested times enter the netlists.
Agreement checks the supplied extrema, not their selection or task acceptance.
"""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from bisect import bisect_left
from pathlib import Path
from tempfile import TemporaryDirectory

SPICE = "44.2"
TOLERANCE = {"line_v": 2e-7, "pad_v": 2e-7, "legacy_v": 2e-5, "deadline_v": 2e-5}
_EDGE = 1e-9
_BEFORE = _EDGE - 5e-17
_AFTER = _EDGE + 5e-17
_FIELDS = {
    "id",
    "channel",
    "kind",
    "state",
    "mode",
    "line_k",
    "driver_k",
    "series_k",
    "shunt_k",
    "load_k",
    "line_pf",
    "pad_pf",
    "legacy_ns",
    "deadline_ns",
    "metrics",
}


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class _Fault(ValueError):
    pass


def _check(test, reason):
    if not test:
        raise _Fault(reason)


def _number(v):
    return type(v) in (int, float) and abs(v) <= 1e12 and math.isfinite(v)


def _closed(case):
    # CC connects a source on assertion. A pulled line connects its sink on low.
    return (case["kind"] == "cc") == (case["state"] == "high")


def _validate(cases):
    _check(type(cases) is list and 1 <= len(cases) <= 24, "case_count")
    ids = set()
    for x in cases:
        _check(type(x) is dict and x.keys() == _FIELDS, "case_fields")
        tag = x["id"]
        _check(
            type(tag) is str and re.fullmatch("[a-zA-Z0-9_.:-]{1,64}", tag) and tag not in ids,
            "case_id",
        )
        ids.add(tag)
        cc = x["kind"] == "cc"
        _check(
            x["kind"] in ("cc", "pull")
            and x["state"] in ("high", "low")
            and x["mode"] in ("loaded", "open", "short")
            and type(x["channel"]) is int
            and 0 <= x["channel"] <= int(cc),
            "case_type",
        )
        for k in ("series_k", "shunt_k"):
            _check(_number(x[k]) and 99 <= x[k] <= 2222, "resistor")
        line, drv = x["line_k"], x["driver_k"]
        _check(
            _number(line)
            and (4.845 <= line <= 5.355 if cc else 9.5 <= line <= 10.5)
            and _number(drv)
            and drv in ((10, 22, 56) if cc else (0.02, 0.08)),
            "source",
        )
        load = x["load_k"]
        dynamic = x["mode"] == "loaded"
        if dynamic:
            _check(
                _number(load)
                and load in (1000, 2000, 4700, 10000)
                and x["line_pf"] in (10, 50)
                and _number(x["pad_pf"])
                and 1 <= x["pad_pf"] <= 1000,
                "probe",
            )
            r = line * drv / (line + drv) if _closed(x) else line
            when = 1.25 * math.log(10) * r * x["line_pf"]
            _check(
                _number(x["legacy_ns"])
                and abs(x["legacy_ns"] - when) < 1e-6
                and x["deadline_ns"] == (60000 if cc else 25000),
                "timing",
            )
        else:
            _check(
                (load is None if x["mode"] == "open" else _number(load) and load == 0)
                and all(x[k] is None for k in ("line_pf", "pad_pf", "legacy_ns", "deadline_ns")),
                "dc_only",
            )
        metrics = x["metrics"]
        keys = TOLERANCE.keys() if dynamic else {"line_v", "pad_v"}
        _check(
            type(metrics) is dict
            and metrics.keys() == keys
            and all(map(_number, metrics.values())),
            "expected",
        )


def _times(x):
    return (0.0, _BEFORE, _AFTER, _EDGE + x["legacy_ns"] * 1e-9, _EDGE + x["deadline_ns"] * 1e-9)


def _deck(cases, transient):
    lines = [
        "Independent transfer fixtures",
        "Vrail src 0 1",
        ".options reltol=1e-9 abstol=1e-15 vntol=1e-12",
    ]
    vectors = ["v(src)"]
    if transient:
        lines.append(".model contact SW vt=0.5 vh=0 ron=1e-5 roff=1e15")
    for i, x in enumerate(cases):
        # Build separate initial and target DC networks. A disconnected leg is
        # physically absent at DC. The transient contains the real switched leg.
        bias, drive = ("0", "src") if x["kind"] == "cc" else ("src", "0")
        for prefix in ("t",) if transient else ("a", "b"):
            key = f"{prefix}{i}"
            line, pad = f"line{key}", f"pad{key}"
            lines.extend(
                [
                    f"Rline{key} {line} {bias} {x['line_k'] * 1000:.16g}",
                    f"Rseries{key} {line} {pad} {x['series_k'] * 1000:.16g}",
                    f"Rshunt{key} {pad} 0 {x['shunt_k'] * 1000:.16g}",
                ]
            )
            if x["mode"] == "short":
                lines.append(f"Vshort{key} {pad} 0 0")
            elif x["mode"] == "loaded":
                lines.append(f"Rload{key} {pad} 0 {x['load_k'] * 1000:.16g}")
            vectors.extend([f"v({line})", f"v({pad})"])
            if transient:
                target = int(_closed(x))
                marks = " ".join(
                    f"{t:.17g} {1 - target if j < 2 else target}" for j, t in enumerate(_times(x))
                )
                lines.extend(
                    [
                        f"Cline{key} {line} 0 {x['line_pf'] * 1e-12:.16g}",
                        f"Cpad{key} {pad} 0 {x['pad_pf'] * 1e-12:.16g}",
                        f"Rdriver{key} d{key} {drive} {x['driver_k'] * 1000:.16g}",
                        f"S{key} {line} d{key} gate{key} 0 contact",
                        f"Vgate{key} gate{key} 0 PWL({marks})",
                    ]
                )
                vectors.append(f"v(gate{key})")
            elif (prefix == "b") == _closed(x):
                lines.append(f"Rdriver{key} {line} {drive} {x['driver_k'] * 1000:.16g}")
    # Constant control plateaus give ngspice explicit breakpoints at the
    # observation times. No capacitor voltage or analytical prediction is set.
    command = f"tran 50n {max(_times(x)[-1] for x in cases):.17g} 0 50n" if transient else "op"
    names = " ".join(vectors)
    lines.extend(
        [
            ".control",
            "set numdgt=16",
            "set wr_singlescale",
            "set wr_vecnames",
            "save " + names,
            command,
            "wrdata observed.txt " + names,
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n", ["time" if transient else "src", *vectors]


def _specs(cases):
    _validate(cases)
    specs = {"dc": (cases, _deck(cases, False))}
    loaded = [x for x in cases if x["mode"] == "loaded"]
    if loaded:
        specs["tran"] = (loaded, _deck(loaded, True))
    return specs


def _invoke(exe, folder, *args):
    p = subprocess.run(
        [exe, "-n", *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=30,
        check=False,
        env={
            "HOME": str(folder.resolve()),
            "LC_ALL": "C",
            "PATH": os.defpath,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
    )
    _check(p.returncode == 0, "ngspice_exit")
    text = p.stdout.decode(errors="replace")
    _check(not re.search(r"(?im)^\s*(fatal|error|warning|aborted)\b", text), "ngspice_diagnostic")
    return text


def _capture(exe, folder, mode, selected, spec):
    deck, columns = spec
    folder.mkdir()
    (folder / "bench.cir").write_text(deck, encoding="ascii")
    _invoke(exe, folder, "-b", "bench.cir")
    rows = []
    with (folder / "observed.txt").open(encoding="ascii") as fp:
        _check(fp.readline().split() == columns, "trace_header")
        for line in fp:
            r = list(map(float, line.split()))
            _check(
                len(r) == len(columns) and all(map(math.isfinite, r)) and abs(r[1] - 1) < 1e-10,
                "trace_values",
            )
            rows.append(r)
            _check(len(rows) <= 25000, "trace_length")
    if mode == "dc":
        _check(len(rows) == 1, "dc_trace")
        return [
            dict(
                id=x["id"],
                initial=rows[0][2 + 4 * i : 4 + 4 * i],
                final=rows[0][4 + 4 * i : 6 + 4 * i],
            )
            for i, x in enumerate(selected)
        ]
    times = [r[0] for r in rows]
    end = max(_times(x)[-1] for x in selected)
    _check(
        len(times) > 100
        and times[0] == 0
        and abs(times[-1] - end) < 1e-17
        and all(0 < b - a <= 5.001e-8 for a, b in zip(times[:-1], times[1:], strict=True)),
        "trace_window",
    )
    result = []
    for i, x in enumerate(selected):
        probes = []
        for t in _times(x):
            j = bisect_left(times, t)
            k = min((max(j - 1, 0), min(j, len(times) - 1)), key=lambda n: abs(times[n] - t))
            probes.append([times[k], *rows[k][2 + 3 * i : 5 + 3 * i]])
        result.append(dict(id=x["id"], samples=probes))
    return result


def _voltage(v):
    return _number(v) and -1e-7 <= v <= 1 + 1e-7


def _dc_values(case, row):
    _check(row.keys() == {"id", "initial", "final"}, "dc_shape")
    for pair in (row["initial"], row["final"]):
        _check(type(pair) is list and len(pair) == 2 and all(map(_voltage, pair)), "dc_voltage")
        if case["mode"] == "short":
            _check(abs(pair[1]) < 1e-10, "short_voltage")
    initial, final = row["initial"], row["final"]
    _check(
        (final[0] > initial[0]) if case["state"] == "high" else (final[0] < initial[0]),
        "dc_direction",
    )
    return dict(line_v=final[0], pad_v=final[1])


def _tran_values(case, row, dc):
    _check(
        row.keys() == {"id", "samples"}
        and type(row["samples"]) is list
        and len(row["samples"]) == 5,
        "sample_count",
    )
    samples = row["samples"]
    for j, (sample, t) in enumerate(zip(samples, _times(case), strict=True)):
        _check(type(sample) is list and len(sample) == 4, "sample_shape")
        when, line, pad, gate = sample
        _check(
            _number(when) and abs(when - t) < 1e-17 and _voltage(line) and _voltage(pad), "sample"
        )
        control = int(_closed(case)) if j >= 2 else int(not _closed(case))
        _check(_number(gate) and abs(gate - control) < 1e-8, "switch_state")
        if j <= 2:
            tol = 2e-7 if j < 2 else 2e-5
            _check(
                abs(line - dc["initial"][0]) <= tol and abs(pad - dc["initial"][1]) <= tol,
                "initial_equilibrium",
            )
    return dict(legacy_v=samples[3][1], deadline_v=samples[4][2])


def _values(selected, observations):
    readings = {}
    for phase, rows in observations.items():
        expected = selected[phase][0]
        _check(type(rows) is list and len(rows) == len(expected), "case_count")
        for case, row in zip(expected, rows, strict=True):
            _check(type(row) is dict and row.get("id") == case["id"], "case_order")
            if phase == "dc":
                readings[case["id"]] = _dc_values(case, row)
    if "tran" in observations:
        dc = {row["id"]: row for row in observations["dc"]}
        for case, row in zip(selected["tran"][0], observations["tran"], strict=True):
            tag = case["id"]
            readings[tag].update(_tran_values(case, row, dc[tag]))
    return readings


def _receipt(specs, version, observations, errors):
    _check(type(observations) is dict and type(errors) is dict, "receipt")
    _check(
        all(type(v) is str and re.fullmatch(r"[A-Za-z0-9_]{1,64}", v) for v in errors.values()),
        "error_code",
    )
    if errors:
        _check(len(errors) == 1 and next(iter(errors)) in {"engine", *specs}, "error_phase")
        phase = next(iter(errors))
        _check(set(observations) == ({"dc"} if phase == "tran" else set()), "partial_trace")
        _check(
            version == SPICE or phase == "engine" and (version is None or type(version) is str),
            "engine_identity",
        )
    else:
        _check(version == SPICE and observations.keys() == specs.keys(), "complete_trace")
    cases = specs["dc"][0]
    readings = _values(specs, observations)
    measurements = []
    disputes = []
    maximum = {}
    for x in cases:
        tag = x["id"]
        reference = x["metrics"]
        values = readings.get(tag, {})
        delta = {k: abs(v - reference[k]) for k, v in values.items()}
        for k, value in delta.items():
            maximum[k] = max(maximum.get(k, 0.0), value)
        differing = [k for k, v in delta.items() if v > TOLERANCE[k]]
        if differing:
            disputes.append(tag)
        measurements.append(
            dict(
                id=tag,
                values=values,
                abs_error=delta,
                disagreement=differing,
                unresolved=sorted(reference.keys() - values.keys()),
            )
        )
    status = "unresolved" if errors else "disagreement" if disputes else "confirmed"
    return dict(
        schema="transferlab.extrema.v1",
        status=status,
        ngspice=version,
        case_count=len(cases),
        cases_sha256=_sha(_json(cases)),
        deck_sha256={k: _sha(spec[0]) for k, (_, spec) in specs.items()},
        observations=observations,
        observations_sha256=_sha(_json(observations)),
        measurements=measurements,
        max_abs_error=maximum,
        absolute_tolerance_v=TOLERANCE.copy(),
        disagreements=disputes,
        errors=errors,
    )


def run(cases, root: Path) -> dict:
    """Run ngspice in the caller's isolated environment. Reject malformed inputs."""
    specs = _specs(cases)
    observations = {}
    version = None
    phase = "engine"
    try:
        exe = shutil.which("ngspice")
        _check(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            text = _invoke(exe, folder, "--version")
            match = re.search(r"\bngspice-([0-9]+(?:\.[0-9]+)*)\b", text)
            version = match[1] if match else None
            _check(version == SPICE, "ngspice_version")
            for phase, (selected, spec) in specs.items():
                rows = _capture(exe, folder / phase, phase, selected, spec)
                _values(specs, observations | {phase: rows})
                observations[phase] = rows
        return _receipt(specs, version, observations, {})
    except _Fault as exc:
        code = str(exc)
    except subprocess.TimeoutExpired:
        code = "ngspice_timeout"
    except (OSError, ArithmeticError, ValueError) as exc:
        code = type(exc).__name__
    observations.pop(phase, None)
    return _receipt(specs, version, observations, {phase: code})


def audit(cases, receipt) -> bool:
    """Verify the recorded reduction. Native provenance requires another run."""
    try:
        rebuilt = _receipt(
            _specs(cases), receipt["ngspice"], receipt["observations"], receipt["errors"]
        )
        return _json(receipt) == _json(rebuilt)
    except (ValueError, TypeError, ArithmeticError, IndexError, KeyError):
        return False
