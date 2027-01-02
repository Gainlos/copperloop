"""Public-input-only planner and assembler. No prior acceptance data or case IDs."""

from itertools import product
from math import ceil

import numpy as np

from . import planner, predictor


def encode(cuts, timing):
    wait, window, reads = timing
    # sltiu t0..t2,a0,cut. Number of true comparisons is 3 minus decoded state.
    words = [
        ceil(cut * 1023) << 20 | 10 << 15 | 3 << 12 | reg << 7 | 0x13
        for reg, cut in enumerate(cuts, 5)
    ]
    literal = (reads << 16) | (window << 9) | (wait << 2) | 3
    upper = (literal + 2048) & ~4095
    words.extend(
        [upper | 10 << 7 | 0x37, ((literal - upper) & 4095) << 20 | 10 << 15 | 10 << 7 | 0x13]
    )
    words.extend((0x20 << 25 | reg << 20 | 10 << 15 | 10 << 7 | 0x33) for reg in (5, 6, 7))
    words.append(0x8067)
    return b"".join(w.to_bytes(4, "little") for w in words).hex() + "\n"


def boards(spec, work):
    rows = planner._circuits(spec, work)
    pairs = planner._locations(spec, False)
    planner._charge(work, "placements", len(pairs) * work["recipes"])
    loads, idx = np.unique([[loc[1] for loc in pair] for pair in pairs], return_inverse=True)
    idx = idx.reshape(len(pairs), 2)
    for triple, _, _, z, amp in rows:
        for c in spec["capacitors_pf"]:
            good = (planner._dynamic(spec, loads, c, z, amp) >= 0).all(axis=1)
            for i in np.flatnonzero(good[idx].all(axis=1)):
                yield (*triple, c), pairs[i][0][0], pairs[i][1][0]


def solve_input(data):
    spec = data["spec"]
    mode = data["mode"]
    original = (tuple(data["design"]), *data["sites"])
    old = tuple(data["timing"])
    work = dict(used=0, budget=spec["budget"], complete=True, acquisitions=0, options=0)
    candidates = [original] if mode in ("keep", "clock") else boards(spec, work)
    clocks = [old] if mode in ("keep", "board") else list(product(*data["axes"]))
    ports = {k: dict(opts) for k, opts in spec["sites"].items()}
    seen = {}
    best = None
    try:
        for hw, clock in product(candidates, clocks):
            design, a, b = hw
            wait, win, n = clock
            duration = wait + win * n + data["gap_us"] * (n - 1)
            if duration > data["deadline_us"]:
                continue
            work["options"] += 1
            nominal = data["hold_pf"]
            schedule = dict(
                wait_us=wait,
                window_us=win,
                reads=n,
                hold_pf=nominal,
                ron_k=data["ron_k"],
                gap_us=data["gap_us"],
            )
            errors = []
            for load in (ports["A"][a], ports["B"][b]):
                key = (design, load, clock)
                if key not in seen:
                    planner._charge(work, "packet", 2048)
                    work["acquisitions"] += work.pop("packet")
                    seen[key] = predictor.estimate(planner, spec, design, load, schedule)
                errors.append(seen[key])
            err = max(errors)
            if err > data["error"] and mode != "keep":
                continue
            rank = (
                int(hw != original) + int(clock != old),
                hw != original,
                sum(x != y for x, y in zip(design, original[0], strict=True)),
                abs(a - original[1]) + abs(b - original[2]),
                duration,
                round(err, 12),
                hw,
                clock,
            )
            if best is None or rank < best[0]:
                best = (
                    rank,
                    dict(
                        design=list(design),
                        sites=[a, b],
                        firmware=encode(data["cuts"], clock),
                        predicted=[round(x, 12) for x in errors],
                    ),
                )
    except planner._Exhausted:
        return dict(status="budget", work=work)
    if not best:
        return dict(status="review", work=work)
    return dict(status="proposed", work=work, **best[1])
