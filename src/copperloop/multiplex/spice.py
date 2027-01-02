"""Batch cross-checks of selected physical GPIO monitor fixtures with ngspice 44.2.

No solver, candidate search or expected reading participates in deck generation.
Agreement is compatibility between two circuit models at the selected corners.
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

from .limits import CAP_SCALE, CAPS, ORDER, PROFILES, RES_SCALE, RESISTORS, SHAPES, SUPPLY_V

SPICE = "44.2"
TOLERANCE = {
    "baseline": 2e-7,
    "dc": 2e-7,
    "clamp": 2e-7,
    "current_ua": 2e-5,
    "tau_us": 2e-6,
    "glitch": 2e-6,
    "settle": 2e-6,
}
_FIELDS = {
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
    "targets",
}
_TARGETS = {f"{side}_{state}" for side in ("low", "high") for state in ORDER} | {
    "fault",
    "legacy",
    "fast",
    "slow",
    "glitch",
    "settle",
}
# Both 1 ps ramps are centered about the ideal switching instant. End the
# separate pulse at its observation time, then actually return the drive to zero.
_EDGE = 1e-9
_SLEW = 1e-12
_DRIVES = ((0, 0, 1, 1, 1, 1), (1, 1, 0, 0, 0, 0), (0, 0, 1, 1, 0, 0))


class _Fault(ValueError):
    pass


def _need(condition, code):
    if not condition:
        raise _Fault(code)


def _number(value):
    return type(value) in (float, int) and abs(value) <= 1e15 and math.isfinite(value)


def _series(values, n):
    return type(values) is list and len(values) == n and all(map(_number, values))


def _table(rows, n):
    return (
        type(rows) is dict
        and rows.keys() == set(ORDER)
        and all(_series(v, n) for v in rows.values())
    )


def _validate(cases):
    """Accept one complete set of de-duplicated corner requests, no model code."""
    _need(type(cases) is list and 1 <= len(cases) <= len(_TARGETS), "cases")
    labels = []
    previous = -1
    signatures = set()
    profiles = list(PROFILES)
    for c in cases:
        _need(type(c) is dict and c.keys() == _FIELDS, "fields")
        tag = c["id"]
        _need(type(tag) is str and re.fullmatch(r"c[0-9]{4}", tag), "id")
        index = int(tag[1:])
        _need(previous < index < 2048, "order")
        previous = index
        bits = [int(bit) for bit in f"{index:011b}"]
        _need(
            type(c["targets"]) is list
            and 1 <= len(c["targets"]) <= len(_TARGETS)
            and all(type(t) is str and t in _TARGETS for t in c["targets"]),
            "targets",
        )
        labels.extend(c["targets"])
        _need(type(c["shape"]) is str and c["shape"] in SHAPES, "shape")
        _need(_series(c["driver_k"], 2) and _series(c["legacy_k"], 2), "drivers")
        _need(
            all(
                _number(c[k])
                for k in _FIELDS
                - {"id", "shape", "driver_k", "legacy_k", "dc", "baseline", "clamp", "targets"}
            ),
            "numeric",
        )
        profiles = [
            p
            for p in profiles
            if c["driver_k"] == [p.driver[i] for i in bits[:2]]
            and c["legacy_k"] == [p.legacy_k[i] for i in bits[2:4]]
            and c["adc_k"] == p.adc_k[bits[7]]
            and c["adc_pf"] == p.adc_pf[bits[9]]
            and c["supply_v"] == SUPPLY_V[bits[10]]
            and c["extra_pf"] >= 0
            and c["sample_us"] == p.sample_us
            and c["pulse_us"] == p.pulse_us
        ]
        _need(profiles, "fixture")
        nominal = []
        for key, bit in zip(("a_k", "b_k", "x_k", "c_pf"), (*bits[4:7], bits[8]), strict=True):
            grid, scale = (CAPS, CAP_SCALE) if key == "c_pf" else (RESISTORS, RES_SCALE)
            values = [v for v in grid if abs(v * scale[bit] - c[key]) < 1e-9]
            _need(len(values) == 1, "parts")
            nominal.append(values[0])
        signatures.add((c["shape"], *nominal, c["extra_pf"]))
        _need(
            _table(c["dc"], 3)
            and _table(c["baseline"], 2)
            and type(c["clamp"]) is dict
            and c["clamp"].keys() == {"0", "1"}
            and all(_table(v, 3) for v in c["clamp"].values()),
            "references",
        )
    _need(
        len(signatures) == 1 and len(labels) == len(_TARGETS) and set(labels) == _TARGETS,
        "coverage",
    )


def _times(c):
    pulse = _EDGE + c["pulse_us"] * 1e-6
    return (
        0.0,
        _EDGE - _SLEW / 2,
        _EDGE + _SLEW / 2,
        pulse,
        pulse + _SLEW,
        _EDGE + c["sample_us"] * 1e-6,
    )


def _network(lines, c, key, drivers, mode):
    """Build the two physical branches and return the exposed probe vectors."""
    a, b, p = (name + key for name in "abp")
    mix = p if c["shape"] == "shunt" else "m" + key
    for i, node in enumerate((a, b)):
        lines.append(f"Rd{node} {drivers[i]} {node} {c['driver_k'][i] * 1000:.16g}")
        lines.append(f"Rl{node} {node} 0 {c['legacy_k'][i] * 1000:.16g}")
    probes = [f"v({a})", f"v({b})"]
    if mode == "baseline":
        return probes
    lines.extend(
        [
            f"Ra{key} {a} {mix} {c['a_k'] * 1000:.16g}",
            f"Rb{key} {b} {mix} {c['b_k'] * 1000:.16g}",
            f"Rx{key} {mix} {'0' if mix == p else p} {c['x_k'] * 1000:.16g}",
        ]
    )
    probes.append(f"v({p})")
    if mode in ("0", "1"):
        lines.append(f"Vclip{key} {p} 0 {int(mode) * c['supply_v']:.16g}")
        return [*probes, f"i(vclip{key})"]
    lines.append(f"Radc{key} {p} 0 {c['adc_k'] * 1000:.16g}")
    if mode == "impedance":
        lines.append(f"Itest{key} 0 {p} 1u")
    if mode == "wave":
        for name in ("c_pf", "adc_pf", "extra_pf"):
            if c[name]:
                lines.append(f"C{name.split('_')[0]}{key} {p} 0 {c[name] * 1e-12:.16g}")
    return probes


def _static(lines, c, i):
    probes = []
    for j, state in enumerate(ORDER):
        suffix = f"{i}x{j}"
        drivers = ("da" + suffix, "db" + suffix)
        for name, level in zip(drivers, state, strict=True):
            lines.append(f"V{name} {name} 0 {int(level) * c['supply_v']:.16g}")
            probes.append(f"v({name})")
        for prefix, mode in zip("bloh", ("baseline", "load", "0", "1"), strict=True):
            probes.extend(_network(lines, c, prefix + suffix, drivers, mode))
    probes.append(_network(lines, c, "z" + str(i), ("0", "0"), "impedance")[-1])
    return probes


def _wave(lines, c, i):
    probes = []
    for j, levels in enumerate(_DRIVES):
        key = f"t{i}x{j}"
        points = " ".join(
            f"{t:.17g} {level * c['supply_v']:.16g}"
            for t, level in zip(_times(c), levels, strict=True)
        )
        drivers = ("da" + key, "db" + key)
        for name in drivers:
            lines.append(f"V{name} {name} 0 PWL({points})")
            probes.append(f"v({name})")
        probes.append(_network(lines, c, key, drivers, "wave")[-1])
    return probes


def _deck(cases, phase):
    lines = [
        "Independent GPIO monitor networks",
        "Vsentry sentry 0 1",
        "Rsentry sentry 0 1meg",
        ".options reltol=1e-9 abstol=1e-15 vntol=1e-12",
    ]
    dc = phase == "dc"
    add = _static if dc else _wave
    groups = [add(lines, c, i) for i, c in enumerate(cases)]
    lines += [
        ".control",
        "set numdgt=16",
        "set wr_singlescale",
        "set wr_vecnames",
        "save v(sentry)",
    ]
    lines.extend("save " + " ".join(v) for v in groups)
    lines.append("op" if dc else f"tran 50n {_times(cases[0])[-1]:.17g} 0 50n")
    for i, group in enumerate(groups):
        lines.append(f"wrdata read{i}.txt v(sentry) " + " ".join(group))
    lines += ["quit", ".endc", ".end"]
    return "\n".join(lines) + "\n", [["sentry" if dc else "time", "v(sentry)", *v] for v in groups]


def _specs(cases):
    _validate(cases)
    return {phase: _deck(cases, phase) for phase in ("dc", "tran")}


def _invoke(exe, folder, *args):
    run = subprocess.run(
        [exe, "-n", *args],
        cwd=folder,
        env={
            "HOME": str(folder.resolve()),
            "XDG_CONFIG_HOME": str(folder.resolve()),
            "XDG_CACHE_HOME": str(folder.resolve()),
            "LC_ALL": "C",
            "PATH": os.defpath,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
        },
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=45,
        check=False,
    )
    _need(run.returncode == 0, "ngspice_exit")
    msg = run.stdout.decode(errors="replace")
    _need(not re.search(r"(?im)^\s*(?:fatal|error|warning|aborted)\b", msg), "ngspice_diagnostic")
    return msg


def _read(path, columns, c, phase):
    dc = phase == "dc"
    marks = _times(c)
    samples = []
    previous = None
    count = 0
    with path.open(encoding="ascii") as stream:
        _need(stream.readline().split() == columns, "trace_header")
        for line in stream:
            count += 1
            data = list(map(float, line.split()))
            _need(
                count <= 25000
                and len(data) == len(columns)
                and all(map(math.isfinite, data))
                and abs(data[1] - 1) < 1e-10,
                "trace_values",
            )
            if dc:
                _need(count == 1, "operating_point")
                values = data[2:]
            else:
                t = data[0]
                _need(t == 0 if previous is None else 0 < t - previous <= 5.001e-8, "trace_step")
                previous = t
                if len(samples) < len(marks) and abs(t - marks[len(samples)]) < 1e-17:
                    samples.append([t, *data[2:]])
    if dc:
        _need(count == 1, "dc_empty")
        return dict(
            id=c["id"],
            states={state: values[i * 15 : i * 15 + 15] for i, state in enumerate(ORDER)},
            probe_v=values[-1],
        )
    _need(
        count > 100 and len(samples) == len(marks) and abs(previous - marks[-1]) < 1e-17,
        "trace_window",
    )
    return dict(id=c["id"], samples=samples)


def _capture(exe, folder, phase, cases, spec):
    folder.mkdir()
    deck, headers = spec
    (folder / "bench.cir").write_text(deck, encoding="ascii")
    _invoke(exe, folder, "-b", "bench.cir")
    return [
        _read(folder / f"read{i}.txt", head, c, phase)
        for i, (c, head) in enumerate(zip(cases, headers, strict=True))
    ]


def _dc_values(c, raw):
    _need(raw.keys() == {"id", "states", "probe_v"} and _table(raw["states"], 15), "dc_shape")
    _need(_number(raw["probe_v"]) and 0 < raw["probe_v"] < 5, "test_current")
    rail = c["supply_v"]
    # With a physical 1 µA source, V at P equals R in MΩ. MΩ × pF = µs.
    tau = raw["probe_v"] * (c["c_pf"] + c["adc_pf"] + c["extra_pf"])
    delta = dict(baseline=0.0, dc=0.0, clamp=0.0, current_ua=0.0, tau_us=abs(tau - c["tau_us"]))
    for state in ORDER:
        sample = raw["states"][state]
        _need(
            all(abs(sample[i] / rail - int(bit)) < 1e-9 for i, bit in enumerate(state)),
            "static_drive",
        )
        for key, part in (("baseline", sample[2:4]), ("dc", sample[4:7])):
            delta[key] = max(
                delta[key], *(abs(v / rail - w) for v, w in zip(part, c[key][state], strict=True))
            )
        for level, start in (("0", 7), ("1", 11)):
            a, b, p, amps = sample[start : start + 4]
            _need(abs(p / rail - int(level)) < 1e-9, "clip_drive")
            va, vb, ua = c["clamp"][level][state]
            delta["clamp"] = max(delta["clamp"], abs(a / rail - va), abs(b / rail - vb))
            # ngspice reports current entering the positive voltage-source terminal.
            delta["current_ua"] = max(delta["current_ua"], abs(-amps * 1e6 - ua))
    return dict(tau_us=tau), delta


def _tran_values(c, raw, dc):
    samples = raw.get("samples")
    times = _times(c)
    _need(
        raw.keys() == {"id", "samples"} and type(samples) is list and len(samples) == len(times),
        "sample_count",
    )
    rail = c["supply_v"]
    low, high = (dc["states"][state][6] / rail for state in ("00", "11"))
    trace = []
    for idx, (sample, t) in enumerate(zip(samples, times, strict=True)):
        _need(_series(sample, 10) and abs(sample[0] - t) < 1e-17, "time_sample")
        voltages = []
        for n, levels in enumerate(_DRIVES):
            a, b, p = sample[1 + 3 * n : 4 + 3 * n]
            _need(
                max(abs(a / rail - levels[idx]), abs(b / rail - levels[idx])) < 1e-8, "wave_drive"
            )
            if idx <= 2:
                start = (low, high)[levels[0]]
                _need(abs(p / rail - start) < (5e-6 if idx == 2 else 2e-7), "initial_dc")
            voltages.append(p / rail)
        trace.append(voltages)
    up, down, pulse = trace[3]
    values = dict(
        rise_glitch=up - low,
        fall_glitch=high - down,
        pulse_peak=pulse - low,
        rise_settle=high - trace[-1][0],
        fall_settle=trace[-1][1] - low,
    )
    _need(trace[-1][2] <= trace[4][2] + 1e-7 and abs(trace[4][2] - pulse) < 5e-6, "pulse_release")
    delta = dict(
        glitch=max(
            abs(values[k] - c["glitch"]) for k in ("rise_glitch", "fall_glitch", "pulse_peak")
        ),
        settle=max(abs(values[k] - c["settle"]) for k in ("rise_settle", "fall_settle")),
    )
    return values, delta


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _receipt(cases, specs, version, observations, errors):
    _need(type(observations) is dict and type(errors) is dict, "receipt")
    if errors:
        _need(len(errors) == 1, "phases")
        phase, code = next(iter(errors.items()))
        _need(
            phase in ("engine", "dc", "tran")
            and type(code) is str
            and re.fullmatch(r"[A-Za-z0-9_]{1,64}", code),
            "error",
        )
        _need(observations.keys() == ({"dc"} if phase == "tran" else set()), "partial_trace")
        _need(
            version == SPICE or phase == "engine" and (version is None or type(version) is str),
            "version",
        )
    else:
        _need(version == SPICE and observations.keys() == specs.keys(), "complete_trace")
    for rows in observations.values():
        _need(type(rows) is list and len(rows) == len(cases), "trace_size")
        _need(
            all(
                type(row) is dict and row.get("id") == c["id"]
                for row, c in zip(rows, cases, strict=True)
            ),
            "trace_order",
        )
    measurements = []
    disputes = []
    largest = {}
    for i, c in enumerate(cases):
        values = {}
        delta = {}
        if "dc" in observations:
            dc = observations["dc"][i]
            values, delta = _dc_values(c, dc)
            if "tran" in observations:
                extra, errors_by_kind = _tran_values(c, observations["tran"][i], dc)
                values.update(extra)
                delta.update(errors_by_kind)
        different = [k for k, error in delta.items() if error > TOLERANCE[k]]
        for k, error in delta.items():
            largest[k] = max(largest.get(k, 0.0), error)
        if different:
            disputes.append(c["id"])
        measurements.append(
            dict(
                id=c["id"],
                values=values,
                max_abs_error=delta,
                disagreement=different,
                unresolved=sorted(TOLERANCE.keys() - delta.keys()),
            )
        )
    return dict(
        schema="multiplex.extrema.v1",
        ngspice=version,
        status="unresolved" if errors else "disagreement" if disputes else "confirmed",
        case_count=len(cases),
        cases_sha256=_sha(_json(cases)),
        deck_sha256={k: _sha(v[0]) for k, v in specs.items()},
        observations=observations,
        observations_sha256=_sha(_json(observations)),
        absolute_tolerance=TOLERANCE.copy(),
        measurements=measurements,
        max_abs_error=largest,
        disagreements=disputes,
        errors=errors,
    )


def run(cases, root: Path) -> dict:
    """Check a complete nodal.spice_cases list inside the caller's isolated runtime."""
    specs = _specs(cases)
    phase = "engine"
    observations = {}
    version = None
    try:
        exe = shutil.which("ngspice")
        _need(exe is not None, "ngspice_missing")
        exe = str(Path(exe).absolute())
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp)
            text = _invoke(exe, folder, "--version")
            match = re.search(r"\bngspice-([0-9]+(?:\.[0-9]+)*)\b", text)
            version = match[1] if match else None
            _need(version == SPICE, "ngspice_version")
            for phase, spec in specs.items():
                rows = _capture(exe, folder / phase, phase, cases, spec)
                # Validate each phase before it can enter a partial receipt.
                for i, (c, row) in enumerate(zip(cases, rows, strict=True)):
                    _need(row["id"] == c["id"], "trace_order")
                    if phase == "dc":
                        _dc_values(c, row)
                    else:
                        _tran_values(c, row, observations["dc"][i])
                observations[phase] = rows
        return _receipt(cases, specs, version, observations, {})
    except _Fault as exc:
        code = str(exc)
    except subprocess.TimeoutExpired:
        code = "ngspice_timeout"
    except (OSError, ArithmeticError, ValueError) as exc:
        code = type(exc).__name__
    observations.pop(phase, None)
    return _receipt(cases, specs, version, observations, {phase: code})


def audit(cases, receipt) -> bool:
    """Replay every comparison on retained SI observations without invoking an engine."""
    try:
        rebuilt = _receipt(
            cases, _specs(cases), receipt["ngspice"], receipt["observations"], receipt["errors"]
        )
        return _json(receipt) == _json(rebuilt)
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
