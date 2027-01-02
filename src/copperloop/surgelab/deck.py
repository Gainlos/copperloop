"""Translate the terminal record into a bounded behavioral circuit model."""

from ..transferlab.contract import need
from . import network as n

COLUMNS = [
    "time",
    "v(src)",
    "v(bat)",
    "v(raw)",
    "v(gate)",
    "v(vin)",
    "i(vbus)",
    "i(vfet)",
    "i(vz)",
    "i(vinlet)",
    "i(vload)",
    "i(vgs)",
]


def build(case, graph):
    event, kind, corner, rh, *_ = case
    need(tuple(case) in n.cases() and graph == n.circuit(kind), "graph")
    p = n.params(kind, corner)
    stops = n.supply(case)
    wave = " ".join(f"{t:.9g}m {v}" for t, v in stops)
    rows = [
        "* VP-AUX input reduced model",
        f"Vbus src 0 PWL({wave})",
        f"Rh src bat {rh}",
        "Vinlet bat inlet 0",
    ]
    if "D2" in graph:
        rows.extend(
            [
                f"Brect inlet raw i=max(0,v(inlet,raw)-{p['vf']})*10+min(0,max(-1,v(inlet,raw)))*{p['leak']}u",
                "Crect inlet raw 15p",
            ]
        )
    else:
        rows.append("Rlink inlet raw .001")
    rows += ["Vfet raw drain 0", "Vz gate z 0", "Vgs gate gz 0", "Vload vin load 0"]
    if "Q1" in graph:
        rows.extend(
            [
                f"Bpass drain vin i=min({p['gm']}*max(0,v(gate,vin)-{p['vth']}),max(0,v(drain,vin)/.021))-max(0,v(vin,drain)-.6)*10",
                "Cgd gate drain 350p",
                "Cgs gate vin 7750p",
                "Cds drain vin 930p",
                f"R15 raw gate {p['rg']}",
                f"C5 gate 0 {p['factor']}u",
                "Bgs gz vin i=max(0,v(gz,vin)-11.9)/20-max(0,v(vin,gz)-.6)*10",
            ]
        )
    else:
        rows.extend(["Rshort drain vin .001", "Rdummy gate 0 1meg", "Rgs gz vin 1t"])
    if "D3" in graph:
        rows.append(f"Bz z 0 i=max(0,v(z)-{p['zener'] - 0.48:.9g})/120-max(0,-v(z)-.6)*10")
    else:
        rows.append("Rdummyz z 0 1t")
    power = p["watts"] if event == "pulse" else 0
    rows.extend(
        [
            f"R16 vin 0 {p['bleed']}",
            f"C6 vin 0 {p['factor'] * 2.2:.8g}u",
            f"C7 vin 0 {p['factor'] * 2.2:.8g}u",
            f"Bload load 0 i={power}*max(0,v(load))/max(400,v(load)*v(load))",
            ".options method=gear reltol=1e-6 vntol=1e-8 abstol=1e-11",
            ".control",
            "set numdgt=12",
            "set wr_vecnames",
            "set wr_singlescale",
            f"tran 5u {stops[-1][0]:.9g}m 0 10u",
            "wrdata data.tsv " + " ".join(COLUMNS[1:]),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii")
