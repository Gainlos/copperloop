"""Extract complete periods, edge snippets and pointwise contact witnesses."""

import gzip
from pathlib import Path

import numpy as np

from ..blind.workorder import digest
from ..lampbench import deck
from ..transferlab.contract import need
from . import schedule as sch


def clock(t):
    d = np.diff(t)
    need(
        0 < t[0] < 0.001 and abs(t[-1] - sch.STOP) < 1e-5 and d.min() > 0 and d.max() < 0.05001,
        "time axis",
    )


def read(raw):
    head, body = raw.split(b"\n", 1)
    need(head.decode().split() == list(deck.COLS), "columns")
    values = np.fromstring(body, sep=" ").reshape((-1, len(deck.COLS)))
    need(values.shape[0] == body.count(b"\n") and np.isfinite(values).all(), "samples")
    values[:, 0] *= 1e6
    clock(values[:, 0])
    return values.T


def part(trace, zero):
    t, current, sw, brake, ctrl, contact, lever = trace
    lo, hi = np.searchsorted(t, [zero, zero + sch.HOLD - sch.EDGE])
    need(hi - lo > 400000, "short")
    phase = t[lo:hi] - zero
    relay = sw[lo:hi]
    values = current[lo:hi] * 1e3
    starts = np.flatnonzero((relay[1:] < 6) & (relay[:-1] >= 6)) + 1
    need(len(starts) > 20, "chatter or no switching")
    charge = np.r_[0, np.cumsum(0.5 * (values[1:] + values[:-1]) * np.diff(phase))]
    avg = np.diff(charge[starts]) / np.diff(phase[starts])
    floor = np.minimum.reduceat(values, starts)[:-1]
    peak = np.maximum.reduceat(values, starts)[:-1]
    clocks = np.rint(1e6 * phase[starts]).astype(np.int64)
    matrix = np.rint(1e6 * np.array([avg, floor, peak]).T).astype(np.int64)
    idx = int(np.searchsorted(phase, 10000))
    currents = abs(contact[lo:hi]) * 1e9
    pick = idx + int(np.argmax(currents[idx:]))
    sub = brake[lo + idx : hi]
    # Min/max, time in ps and current in nA for lossless integer thresholds.
    sampled = np.arange(-5.0, 75.001, 0.1)
    return dict(
        clocks=clocks.tolist(),
        amps=matrix.tolist(),
        post=int(len(sub)),
        contact=[
            round(float(currents[idx - 1])),
            round(float(currents[idx])),
            round(float(currents[pick])),
        ],
        times=[int(round(phase[j] * 1e6)) for j in (idx - 1, idx, pick, len(phase) - 1)],
        brake=[round(float(x) * 1e6) for x in (sub.min(), sub.max())],
        edge=[
            np.rint(np.interp(sampled + zero, t, signal) * 1e6).astype(np.int64).tolist()
            for signal in (current, contact, ctrl, lever)
        ],
    )


def measure(folder, graph, i):
    case = sch.cases()[i]
    p = Path(folder) / f"{i:02d}.tsv.gz"
    need(not p.is_symlink() and p.is_file() and p.stat().st_size < 100_000_000, "raw")
    raw = gzip.decompress(p.read_bytes())
    trace = read(raw)
    return dict(
        case=case,
        samples=trace.shape[1],
        source=digest(raw),
        circuit=digest(sch.netlist(graph, case)),
        phases=[part(trace, sch.PRE + sch.EDGE + delay) for delay in (0, sch.HOLD)],
    )
