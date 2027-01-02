"""Offline, batched dynamic scans for isolated 3 x 3 key matrices.

Each action gets a separate copy of the network with its own row and column
nodes. Only ideal supply and switch controls are shared. Contacts are fixed
during a three-row sweep, beginning from a drivers-off DC operating point.
"""

import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

_VERSION = "44.2"
_THRESHOLDS = (0.99, 2.31)
_STEPS = (200, 100)
_LIMIT = 0.0005
_SAMPLE = (9, 19, 29)
_CORNER = {
    "fast": dict(pull_ohm=9500, drive_ohm=15, contact_ohm=0.5, column_pf=48, row_pf=32),
    "slow": dict(pull_ohm=10500, drive_ohm=25, contact_ohm=2, column_pf=72, row_pf=48),
}
_DIODE = ".model keydiode D(Is=2n N=1.45 Rs=1.5 Cjo=2p Tt=1n)"


def _check(valid, code):
    if not valid:
        raise ValueError(code)


def _inputs(slots, diodes, actions):
    for seq in (slots, diodes):
        _check(type(seq) is list and len(seq) == 9 and all(type(x) is int for x in seq), "keys")
    _check(sorted(slots) == list(range(9)), "slots")
    _check(set(diodes) <= {-1, 0, 1}, "diodes")
    _check(type(actions) is list and 1 <= len(actions) <= 53, "actions")
    seen = set()
    for action in actions:
        _check(
            type(action) is tuple
            and len(action) <= 3
            and all(type(key) is int and 0 <= key < 9 for key in action)
            and len(set(action)) == len(action)
            and frozenset(action) not in seen,
            "action",
        )
        seen.add(frozenset(action))


def _json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _columns(count):
    return [f"c{i}" for i in range(3 * count)]


def _deck(slots, diodes, actions, corner, step):
    """Build a numeric-only deck. Pressed switches use finite contact resistance."""
    p = _CORNER[corner]
    signature = _hash(_json([slots, diodes, actions]))
    rows = [
        f"* synthetic keypad {signature} {corner} {step} ns",
        "Vdd vdd 0 3.3",
        # The dummy source forces solver breakpoints at the precise sample times.
        "Vtick tk 0 PWL(0 0 9u 1 19u 0 29u 1 30u 0)",
        _DIODE,
        f".model pullsw SW(Ron={p['drive_ohm']} Roff=10G Vt=.5 Vh=.01)",
        ".options temp=27 tnom=27 method=gear maxord=2 reltol=1e-5 abstol=1e-12 vntol=1e-7 klu",
    ]
    for row in range(3):
        start = 2 + 10 * row
        rows.append(
            f"Vg{row} g{row} 0 PWL(0 0 {start}u 0 {start}.1u 1 {start + 7}.8u 1 {start + 7}.9u 0)"
        )
    for a, action in enumerate(actions):
        for i in range(3):
            n = 3 * a + i
            rows.extend(
                [
                    f"Rp{n} vdd c{n} {p['pull_ohm']}",
                    f"Cc{n} c{n} 0 {p['column_pf']}p",
                    f"Cr{n} r{n} 0 {p['row_pf']}p",
                    f"Sd{n} r{n} 0 g{i} 0 pullsw",
                ]
            )
        # An open switch is represented by its terminal leakage and coupling,
        # rather than introducing a floating diode node behind an open contact.
        for k, slot in enumerate(slots):
            r, c = divmod(slot, 3)
            col, row = f"c{3 * a + c}", f"r{3 * a + r}"
            n = 9 * a + k
            if k not in action:
                rows.extend([f"Ro{n} {col} {row} 100G", f"Co{n} {col} {row} .2p"])
                continue
            if diodes[k]:
                mid = f"d{n}"
                anode, cathode = (col, mid) if diodes[k] == 1 else (mid, col)
                rows.append(f"Dk{n} {anode} {cathode} keydiode")
                col = mid
            rows.append(f"Rk{n} {col} {row} {p['contact_ohm']}")
    names = _columns(len(actions))
    rows.extend(
        [
            ".save " + " ".join(f"v({n})" for n in names),
            ".control",
            "set numdgt=17",
            "set wr_singlescale",
            "set wr_vecnames",
            f"tran {step}n 30u 0 {step}n",
            "wrdata probes.tsv " + " ".join(names),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii")


def _parse(stream, count):
    names = _columns(count)
    _check(stream.readline().split() == ["time", *names], "column_labels")
    at = []
    last = -1
    for line in stream:
        prefix = line.split(None, 1)
        _check(len(prefix) == 2, "sample_row")
        t = float(prefix[0])
        _check(t > last and math.isfinite(t) and (last >= 0 or t == 0), "time_axis")
        last = t
        if len(at) < 3 and abs(t - _SAMPLE[len(at)] * 1e-6) < 1e-15:
            row = list(map(float, prefix[1].split()))
            _check(len(row) == len(names) and all(math.isfinite(v) for v in row), "probe_data")
            at.append(row)
    _check(len(at) == 3 and abs(last - 30e-6) < 1e-15, "incomplete_scan")
    return [[round(v, 12) for row in at for v in row[i * 3 : i * 3 + 3]] for i in range(count)]


def _run(deck, count):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "matrix.cir").write_bytes(deck)
        proc = subprocess.run(
            ["ngspice", "-n", "-b", "matrix.cir"], cwd=work, capture_output=True, timeout=60
        )
        _check(
            proc.returncode == 0
            and f"ngspice-{_VERSION} done".encode("ascii") in proc.stdout
            and not re.search(
                rb"error|too small|aborted|singular matrix|failed", proc.stderr, re.I
            ),
            "solver_failed",
        )
        with (root / "probes.tsv").open("r", encoding="ascii") as stream:
            return _parse(stream, count)


def _pattern(action, coarse, fine):
    """Margin is the worst slack across the two solutions to the same rail."""
    for values in (coarse, fine):
        _check(
            type(values) is list
            and len(values) == 9
            and all(
                type(v) is float and math.isfinite(v) and -0.1 <= v <= 3.4 and v == round(v, 12)
                for v in values
            ),
            "voltage_data",
        )
    bits, margin, delta = [], [], []
    for x, y in zip(coarse, fine, strict=True):
        low = round(_THRESHOLDS[0] - max(x, y), 12)
        high = round(min(x, y) - _THRESHOLDS[1], 12)
        error = round(abs(x - y), 12)
        bit = "0" if low >= 0 else "1" if high >= 0 else "?"
        bits.append("?" if error > _LIMIT else bit)
        delta.append(error)
        margin.append(max(low, high))
    return dict(
        action=list(action),
        bits="".join(bits),
        volts=fine,
        coarse_v=coarse,
        margin_v=margin,
        delta_v=delta,
    )


def _summarize(slots, diodes, actions, observations):
    model = dict(
        vdd_v=3.3,
        temperature_c=27,
        thresholds_v=list(_THRESHOLDS),
        switch_off_ohm=10**10,
        switch_threshold_v=0.5,
        switch_half_hysteresis_v=0.01,
        open_key_ohm=10**11,
        open_key_pf=0.2,
        diode=_DIODE,
        drive_rise_us=[2, 12, 22],
        drive_fall_us=[9.8, 19.8, 29.8],
        edge_us=0.1,
        sample_us=list(_SAMPLE),
        stop_us=30,
        integrator="Gear-2",
        relative_tolerance=1e-5,
        absolute_current_tolerance_a=1e-12,
        absolute_voltage_tolerance_v=1e-7,
        max_steps_ns=list(_STEPS),
        max_delta_limit_v=_LIMIT,
        initial_state="drivers_off_dc",
        voltage_digits=12,
    )
    runs = []
    for corner, spec in _CORNER.items():
        coarse, fine = observations[corner]
        patterns = [_pattern(a, c, f) for a, c, f in zip(actions, coarse, fine, strict=True)]
        stimulus = [_hash(_deck(slots, diodes, actions, corner, t)) for t in _STEPS]
        runs.append(
            dict(
                corner=corner,
                parameters=spec.copy(),
                stimulus=stimulus,
                patterns=patterns,
                samples_sha256=_hash(_json([coarse, fine])),
                max_delta_v=max(max(x["delta_v"]) for x in patterns),
                min_margin_v=min(min(x["margin_v"]) for x in patterns),
                uncertain=sum(x["bits"].count("?") for x in patterns),
            )
        )
    worst = max(r["max_delta_v"] for r in runs)
    return dict(
        version=_VERSION,
        inputs_sha256=_hash(_json([slots, diodes, actions])),
        model=model,
        runs=runs,
        max_delta_v=worst,
        converged=worst <= _LIMIT,
        min_margin_v=min(r["min_margin_v"] for r in runs),
        uncertain=sum(r["uncertain"] for r in runs),
    )


def measure(slots: list[int], diodes: list[int], actions: list[tuple[int, ...]]) -> dict:
    """Run four offline transient jobs, never comparing with intended key codes.

    The two tolerances are paired synthetic endpoints, not population bounds.
    A key diode with sign 1 has its anode on the column. Slots are row-major.
    The returned voltages follow the same order. A question mark is never a bit.
    Steps are maximum integration steps, with adaptive refinement by ngspice.
    """
    _inputs(slots, diodes, actions)
    observations = {
        corner: [_run(_deck(slots, diodes, actions, corner, step), len(actions)) for step in _STEPS]
        for corner in _CORNER
    }
    return _summarize(slots, diodes, actions, observations)


def audit(
    slots: list[int], diodes: list[int], actions: list[tuple[int, ...]], result: dict
) -> bool:
    """Rebuild decks and decisions offline, retaining unknown bits as unknown.

    This checks the consistency of recorded observations, not their provenance.
    A caller must separately reject '?' in any required pattern. Nonconvergence
    or inconsistent observations raise ValueError. No simulator is launched.
    """
    _inputs(slots, diodes, actions)
    try:
        _check(type(result) is dict and type(result["runs"]) is list, "report")
        observations = {}
        for name, run in zip(_CORNER, result["runs"], strict=True):
            patterns = run["patterns"]
            _check(type(patterns) is list and len(patterns) == len(actions), "case_count")
            observations[name] = [[p[field] for p in patterns] for field in ("coarse_v", "volts")]
        replay = _summarize(slots, diodes, actions, observations)
        _check(replay == result and _json(replay) == _json(result), "replay")
        _check(replay["converged"], "step_disagreement")
    except (KeyError, TypeError, OverflowError, IndexError) as exc:
        raise ValueError("report_shape") from exc
    return True
