"""Fresh sampled response of the verified physical front end. One independent run per stimulus."""

from dataclasses import replace
from io import StringIO

import numpy as np

from ..design import network
from ..functional import spice
from ..functional.spec import Scenario, corners, si, voltage
from .spec import END, LOADS, PERIOD, PHASES, REFERENCE, TRACES

GRID_US = 25
TICKS = tuple(sorted(t for phase in PHASES for t in range(phase, END, PERIOD)))


def deck(task, stimulus):
    sequence = ["0 0"]
    for i, t in enumerate(stimulus.transitions_us):
        before, after = (0, REFERENCE) if i % 2 == 0 else (REFERENCE, 0)
        sequence.extend([f"{t}u {before}", f"{t + 1}u {after}"])
    lines = [
        "CopperLoop W01",
        ".options reltol=1e-8 abstol=1e-14 vntol=1e-11",
        f"Vdrive input 0 PWL({' '.join(sequence)})",
    ]
    signals = {}
    for load in LOADS:
        for corner, scales in corners(task):
            index = len(signals) + 1
            nodes = {
                "VIN": "input",
                "GND": "0",
                **{k: f"{k.lower()}{index}" for k in ("OUT", "A", "B")},
            }
            out = nodes["OUT"]
            for part in task.parts:
                value = si(part.start) * scales[part.ref]
                lines.append(f"{part.ref}_{index} {nodes[part.a]} {nodes[part.b]} {value:.14g}")
            lines.append(f"Rload{index} {out} 0 {load}")
            signals[f"v({out})"] = (load, corner)
    columns = " ".join(signals)
    lines.extend(
        [
            f".tran {GRID_US}u {END}u 0 0.5u",
            ".control",
            "set wr_singlescale",
            "set wr_vecnames",
            "set numdgt=15",
            "run",
            f"linearize {columns}",
            f"wrdata samples.tsv {columns}",
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(lines), signals


def extract(folder, signals):
    log = (folder / "engine.log").read_text(encoding="utf8").lower()
    if any(
        k in log
        for k in (
            "error:",
            "warning:",
            "fatal",
            "simulation interrupted",
            "aborted",
            "timestep too small",
        )
    ):
        raise spice.SimulatorError("controller_diagnostic")
    text = (folder / "samples.tsv").read_text(encoding="ascii")
    header, _, body = text.partition("\n")
    if header.split() != ["time", *signals]:
        raise spice.SimulatorError("controller_channels")
    values = np.loadtxt(StringIO(body))
    if values.shape != (END // GRID_US + 1, len(signals) + 1) or not np.all(np.isfinite(values)):
        raise spice.SimulatorError("controller_grid")
    if not np.allclose(values[:, 0] * 1e6, np.arange(0, END + 1, GRID_US), rtol=0, atol=1e-7):
        raise spice.SimulatorError("controller_time")
    selected = values[np.array(TICKS) // GRID_US, 1:]
    return selected.T.tolist()


def run(task, folder):
    data = {}
    for trace in TRACES:
        path = folder / trace.name
        path.mkdir(parents=True)
        text, signals = deck(task, trace)
        (path / "front.cir").write_text(text, encoding="ascii")
        log = spice._run("-n", "-b", "front.cir", folder=path)
        (path / "engine.log").write_text(log, encoding="utf8")
        data[trace.name] = extract(path, signals)
    return data


def analytical(task):
    # Superpose the response of one 1 us ramp for every edge, with its actual sign.
    delays = sorted(
        {t - edge for tr in TRACES for t in TICKS for edge in tr.transitions_us if t > edge}
    )
    scenes = tuple(
        Scenario(
            str(load), 0, REFERENCE, 0, load, 0, tuple(voltage(us, 0, REFERENCE) for us in delays)
        )
        for load in LOADS
    )
    single = replace(task, scenarios=scenes)
    result = {
        (int(load), check.us): values[0]
        for load, check, values in network.predict(single, [single.initial])
    }
    output = {}
    for tr in TRACES:
        channels = []
        for load in LOADS:
            y = np.zeros((len(list(corners(task))), len(TICKS)))
            for j, t in enumerate(TICKS):
                for i, edge in enumerate(tr.transitions_us):
                    if t > edge:
                        y[:, j] += (-1 if i % 2 else 1) * result[load, t - edge]
            channels.append(y)
        output[tr.name] = np.vstack(channels)
    return output
