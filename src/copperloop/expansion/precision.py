"""Secondary simulation of *all* near-limit readings, preserving the first study."""

import gzip
import json
import math
import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.grade import engines, write_json
from ..suite.audit import read
from ..suite.pack import digest, require
from . import audit, bench, grade, spec

STEPS = (0.1, 0.05, 0.025)
WINDOW = {"vout": 25e-6, "vaux": 25e-6, "isupply": 1e-8}
TOL = {"vout": 2.5e-7, "vaux": 2.5e-7, "isupply": 2e-10}
PROTOCOL = "copperloop-coupled-precision-1"


def near(check, value):
    return min(abs(value - check.low), abs(value - check.high)) <= WINDOW[check.signal]


def inside(check, value):
    return check.low <= value <= check.high


def target_cases():
    return [
        (e, idx, corner, c)
        for e in spec.EVENTS
        for idx, (corner, _) in enumerate(spec.corners())
        for c in e.checks
    ]


def netlist(event, idx, check, devices, step):
    # The original deck contains independent parts per corner with only node zero in common.
    # Reuse its exact voltage sources and component strings and retain just one circuit.
    whole, _ = bench.deck(event, devices)
    lines = whole.splitlines()
    selected = [
        line
        for line in lines[2:]
        if not line.startswith(".") and re.search(r"(?<![0-9])" + str(idx) + r"$", line.split()[0])
    ]
    require(
        sum(s.startswith("Vsrc") for s in selected) == 1
        and sum("_" in s.split()[0] for s in selected) == len(devices),
        "corner extraction",
    )
    vector = {"vout": f"v(nOUT{idx})", "vaux": f"v(nB{idx})", "isupply": f"i(Vsrc{idx})"}[
        check.signal
    ]
    end = spice.T0 + check.us + 2
    return "\n".join(
        [
            *lines[:2],
            *selected,
            f".tran {step}u {end}u {end - 4}u {step}u",
            ".control",
            "set numdgt=16",
            "run",
            f"wrdata sample.dat {vector}",
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )


def simulate(text, check):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "probe.cir").write_text(text, encoding="ascii")
        output = spice._run("-n", "-b", "probe.cir", folder=folder)
        if re.search("(?im)^\\s*(?:warning|error|fatal)\\b|timestep too small", output):
            raise spice.SimulatorError("waveform_diagnostic")
        path = folder / "sample.dat"
        require(path.stat().st_size < 16 * 1024 * 1024, "waveform_size")
        target = (check.us + spice.T0) * 1e-6
        prev = None
        with path.open(encoding="ascii") as stream:
            for line in stream:
                t, v = map(float, line.split())
                if check.signal == "isupply":
                    v = -v
                if t >= target and prev:
                    return [prev, [t, v]]
                prev = [t, v]
    raise spice.SimulatorError("no_bracket")


def interpolate(pairs, check, step):
    (a, x), (b, y) = pairs
    target = (check.us + spice.T0) * 1e-6
    require(
        all(type(z) in (int, float) and math.isfinite(z) for z in (a, b, x, y))
        and a < target <= b
        and b - a <= step * 1e-6 * (1 + 1e-8),
        "time bracket",
    )
    return x + (y - x) * (target - a) / (b - a)


def replay(row, event, idx, corner, check, offset, source):
    samples = []
    values = []
    for i, step in enumerate(STEPS):
        text = netlist(event, idx, check, row["board"]["devices"], step)
        tag = sha256(text.encode()).hexdigest()
        bracket = simulate(text, check) if source is None else source["samples"][i]["bracket"]
        samples.append(dict(step_us=step, deck_sha256=tag, bracket=bracket))
        values.append(interpolate(bracket, check, step))
    a, b = values[-2:]
    stable = abs(a - b) <= TOL[check.signal] and inside(check, a) == inside(check, b)
    prior = row["values"][offset]
    reading = dict(
        id=row["id"],
        index=offset,
        event=event.key,
        corner=corner,
        signal=check.signal,
        us=check.us,
        original=prior,
        low=check.low,
        high=check.high,
        samples=samples,
    )
    if source is not None:
        require(digest(reading) == digest(source), "different precision probe")
    return reading, b, stable, inside(check, prior) != inside(check, b)


def review(archive, *, out=None, source_archive=None, rows_out=None):
    if out:
        require(
            engines() == TARGET and not out.resolve().is_relative_to(archive.resolve()),
            "Separate output and pinned engines required",
        )
    base = archive if out else (source_archive or archive.parent)
    raw_digest = read(base / "summary.json")["readings_sha256"]
    with gzip.open(base / audit.EVIDENCE, "rb") as stream:
        raw = stream.read(audit.MAX_ARCHIVE + 1)
    require(
        len(raw) <= audit.MAX_ARCHIVE and sha256(raw).hexdigest() == raw_digest, "census evidence"
    )
    data = json.loads(raw)
    initial = audit.summarize(data)
    require(
        initial["census"]
        and initial["count"] == initial["measured"]
        and digest(dict(**initial, readings_sha256=raw_digest))
        == digest(read(base / "summary.json")),
        "Complete original catalogue required",
    )
    prior = None if out else read(archive / "measurements.json")
    targets = target_cases()
    collected = []
    changed_points = []
    changed_tasks = []
    cases = set()
    for row in data["readings"]:
        selected = [
            (ix, item) for ix, item in enumerate(targets) if near(item[-1], row["values"][ix])
        ]
        if not selected:
            continue
        key = row["id"]
        cases.add(key)
        before = grade.result(row["board"], row["values"])
        for ix, item in selected:
            source = None if prior is None else prior[len(collected)]
            sample, value, stable, changed = replay(row, *item, ix, source)
            require(stable, "Unresolved precision probe")
            collected.append(sample)
            if changed:
                changed_points.append(
                    dict(id=key, index=ix, original=sample["original"], reviewed=value)
                )
            row["values"][ix] = value
        after = grade.result(row["board"], row["values"])
        if before["status"] != after["status"]:
            changed_tasks.append(dict(id=key, before=before["status"], after=after["status"]))
    revised = audit.summarize(data, rows_out=rows_out)
    result = dict(
        protocol=PROTOCOL,
        source_sha256=raw_digest,
        window=WINDOW,
        tolerance=TOL,
        steps_us=list(STEPS),
        probes=len(collected),
        cases=len(cases),
        changed_points=changed_points,
        changed_tasks=changed_tasks,
        measurements_sha256=digest(collected),
        initial=initial["status"],
        reviewed=revised,
        accepted=revised["accepted"],
    )
    if out:
        out.mkdir(exist_ok=False, parents=True)
        write_json(out / "measurements.json", collected)
        write_json(out / "summary.json", result)
    else:
        require(
            digest(collected) == digest(prior)
            and digest(result) == digest(read(archive / "summary.json")),
            "Changed precision audit",
        )
    return result
