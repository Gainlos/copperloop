"""Independent passive-network and LDO equations under imposed switch records."""

import numpy as np

from ..transferlab.contract import need


def wave(name, t, values, threshold):
    result = [name + " PWL(0 " + f"{values[0]:.11g}"]
    for idx in range(1, len(t)):
        if abs(values[idx] - values[idx - 1]) > threshold:
            result.append(f"+ {t[idx] - 0.000001:.7f}u {values[idx - 1]:.11g}")
        result.append(f"+ {t[idx]:.7f}u {values[idx]:.11g}")
    result[-1] += ")"
    return result


def deck(record, mutate=False):
    _, _, _, _, top, bottom, ca, L, cap, _, ref, c5, _ = record["parameters"]
    t, on, coast, current, v, ramp, fb, sw, load, aux, light, ldo = np.array(record["trace"]).T
    t = t - t[0]
    need(t[-1] == 80 and not coast.any(), "continuous replay")
    if mutate:
        # Suppress a complete imposed on-time without changing the measured input.
        edges = np.flatnonzero(np.diff(on) > 0) + 1
        start = edges[len(edges) // 2]
        stop = np.flatnonzero(on[start:] == 0)[0] + start
        sw[start:stop] = 0
    rows = ["* replay of imposed drive voltages"]
    rows.extend(wave("Vsw sw 0", t, sw, 1.0))
    rows.extend(wave("Iload out 0", t, load - ldo, 0.001))
    rows.extend(
        [
            f"L2 sw coil {L}u ic={current[0]}",
            "Rdcr coil out .186",
            f"Cout out 0 {cap}u ic={v[0]}",
            "R22 sw ramp 453k",
            f"C11 ramp out {ca}u ic={ramp[0] - v[0]:.11g}",
            f"C12 ramp fb 56p ic={ramp[0] - fb[0]:.11g}",
            f"R20 out fb {top}",
            f"R21 fb 0 {bottom}",
            f"Bpass out aux i=min(max(0,4*({ref}-v(aux))),max(0,min(.2,v(out,aux)/1.25)))",
            f"Caux aux 0 {c5}u ic={aux[0]}",
            "Ilogic aux 0 PWL(0 .0555 19.999999u .0555 20u .055)",
            ".options method=gear reltol=1e-7 vntol=1e-9 abstol=1e-11",
            ".control",
            "set wr_vecnames",
            "set wr_singlescale",
            "set numdgt=13",
            "tran 5n 80u 0 5n uic",
            "wrdata data.tsv i(l2) v(out) v(ramp) v(fb) v(aux)",
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii")


def compare(record, raw):
    header, body = raw.split(b"\n", 1)
    need(header.split() == b"time i(l2) v(out) v(ramp) v(fb) v(aux)".split(), "header")
    rawvals = np.fromstring(body, sep=" ").reshape((-1, 6))
    time = rawvals[:, 0] * 1e6
    need(
        len(time) == body.count(b"\n")
        and np.isfinite(rawvals).all()
        and time[0] < 0.0001
        and abs(time[-1] - 80) < 1e-6
        and np.diff(time).min() >= 0
        and np.diff(time).max() <= 0.0051,
        "clock",
    )
    t, *ys = np.array(record["trace"]).T
    cols = (2, 3, 4, 5, 8)
    delta = []
    for k, column in enumerate(cols):
        actual = np.interp(t[1:] - t[0], time, rawvals[:, k + 1])
        delta.append(round(float(max(abs(actual - ys[column][1:])) * 1e6), 4))
    return dict(points=len(time), micro=delta)
