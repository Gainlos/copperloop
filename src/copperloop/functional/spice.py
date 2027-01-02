"""Native transient analysis. Simulator statements originate only in trusted task code."""

import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from .spec import corners, si

T0 = 100  # us of quiescence before the stimulus
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
RESULT = re.compile(rf"^(cl\d+)\s*=\s*({NUMBER})\s*$", re.ASCII)


class SimulatorError(RuntimeError):
    """An infrastructure fault, never a measured failure of an electrical requirement."""


def _run(*args, folder):
    exe = shutil.which("ngspice")
    if not exe:
        raise SimulatorError("ngspice_missing")
    try:
        proc = subprocess.run(
            [exe, *args],
            cwd=folder,
            env={"HOME": str(folder.resolve()), "LC_ALL": "C", "PATH": os.defpath},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise SimulatorError("ngspice_timeout") from exc
    except OSError as exc:
        raise SimulatorError("ngspice_unavailable") from exc
    if proc.returncode:
        raise SimulatorError("ngspice_exit")
    return proc.stdout


def version(folder):
    match = re.search(r"ngspice-([0-9]+(?:\.[0-9]+)*)\b", _run("-n", "--version", folder=folder))
    if not match:
        raise SimulatorError("ngspice_version_unknown")
    return match[1]


def _pulse(base, level, width):
    if base == level:
        return f"DC {base}"
    points = f"0 {base} {T0}u {base} {T0 + 1}u {level}"
    if width:
        points += f" {T0 + width}u {level} {T0 + width + 1}u {base}"
    return "PWL(" + points + ")"


def deck(task, records, *, legacy=False):
    """One isolated circuit per tolerance corner and stimulus in a single batch."""
    choices = {ref: v[0] for ref, v in records.items()}
    task.validate(choices)
    step = "1u" if legacy else "0.1u"
    precision = (
        "reltol=1e-6 abstol=1e-12 vntol=1e-9" if legacy else "reltol=1e-8 abstol=1e-14 vntol=1e-11"
    )
    lines = ["CopperLoop passive coupon", ".options " + precision]
    probes = {}
    stop = 0
    instances = 0
    for scene in task.scenarios:
        for corner, scales in corners(task):
            instances += 1
            suffix = str(instances)
            names = {"GND": "0", "VIN": "in" + suffix, "OUT": "out" + suffix, "MID": "mid" + suffix}
            source = "Vdrive" + suffix
            lines.append(
                f"{source} {names['VIN']} 0 {_pulse(scene.dc, scene.level, scene.width_us)}"
            )
            for part in task.parts:
                value, a, b = records[part.ref]
                if (a, b) != (part.a, part.b):
                    raise SimulatorError("unexpected_connectivity")
                adjusted = si(value) * scales[part.ref]
                lines.append(f"{part.ref}_{suffix} {names[a]} {names[b]} {adjusted:.14g}")
            lines.append(f"Rload{suffix} {names['OUT']} 0 {scene.load_ohm}")
            if scene.sink_a:
                lines.append(
                    f"Iload{suffix} {names['OUT']} 0 {_pulse(0, scene.sink_a, scene.width_us)}"
                )
            for check in scene.checks:
                idx = f"cl{len(probes)}"
                signal = {"vout": f"v({names['OUT']})", "isupply": f"i({source})"}[check.signal]
                at = T0 + check.us
                lines.append(f".measure tran {idx} FIND {signal} AT={at}u")
                probes[idx] = (scene.key, corner, check)
                stop = max(stop, at)
    lines.extend([f".tran {step} {stop + 10}u 0 {step}", ".end", ""])
    return "\n".join(lines), probes


def observations(log, probes):
    if re.search(
        r"(?im)^\s*(?:error|fatal|warning)\b|simulation interrupted|timestep too small|aborted", log
    ):
        raise SimulatorError("ngspice_diagnostic")
    found = {}
    for line in log.splitlines():
        if not line.lstrip().startswith("cl"):
            continue
        m = RESULT.fullmatch(line.strip())
        if not m:
            if re.match(r"cl\d+", line.lstrip()):
                raise SimulatorError("ngspice_invalid_measurement")
            continue
        key, value = m.groups()
        if key not in probes or key in found or not math.isfinite(float(value)):
            raise SimulatorError("ngspice_invalid_measurement")
        found[key] = float(value)
    if found.keys() != probes.keys():
        raise SimulatorError("ngspice_incomplete")
    return found


def measurements(log, probes):
    found = observations(log, probes)
    return [
        (scene, corner, check, found[k] * (-1 if check.signal == "isupply" else 1))
        for k, (scene, corner, check) in probes.items()
    ]


def simulate(task, records, folder: Path):
    text, probes = deck(task, records)
    (folder / "test.cir").write_text(text, encoding="ascii")
    log = _run("-n", "-b", "test.cir", folder=folder)
    (folder / "simulation.log").write_text(log, encoding="utf8")
    return measurements(log, probes)
