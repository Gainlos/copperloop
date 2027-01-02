"""Emit a closed-loop relay model, only after validating the ordered terminals."""

from math import exp

from ..leverlab import fixture as f
from ..lightlab import readback as r
from ..lightlab import stock as s
from ..transferlab.contract import need

EVENTS = (
    ("tail", 4700, 0, 25),
    ("brake", 1000, 0, 25),
    ("open", 1e12, 0, 25),
    ("restored_open", 1000, 0, 25),
    ("short", 0.001, 0, 25),
    ("restored_short", 1000, 0, 25),
    ("bridge", 10, 0, 25),
    ("restored_bridge", 1000, 0, 25),
    ("injected", 100, 12, 25),
    ("restored_injected", 1000, 0, 25),
    ("warm", 1000, 0, 60),
    ("warmer", 1000, 0, 75),
    ("hot", 1000, 0, 90),
    ("cooled", 1000, 0, 25),
    ("released", 4700, 0, 25),
)
DT = 200
COLS = ("time", "i(l1)", "v(swl)", "v(brake)", "v(ctrl)", "i(vm)", "v(lever)")
NORMAL = (4930, 51000, 10700)
LOW = (1600, 51000, 10700)
ISOLATED = (2230, 22000, 6040)


def stimulus(name, items):
    values = [f"0 {items[0]:.11g}"]
    for k, (a, b) in enumerate(zip(items[:-1], items[1:], strict=True), 1):
        if a != b:
            values.extend([f"{DT * k}u {a:.11g}", f"{DT * k + 0.1:.1f}u {b:.11g}"])
    return f"V{name} {name} 0 PWL(" + " ".join(values) + ")"


def sweep():
    for key in ("joint", "fixed", "nominal", "alternative1"):
        for rail, logic in ((11.4, 4.75), (12.0, 5.0), (12.6, 5.25)):
            for lamp in (6, 8):
                yield key, rail, logic, lamp, "normal", 50
    for mode in ("swap", "contact", "shunt", "scaled", "refine", "isolated"):
        for lamp in (6, 8):
            yield "joint", 12.0, 5.0, lamp, mode, (10 if mode == "refine" else 50)


def netlist(graph, args):
    r.inspect(graph)
    key, rail, logic, lamp, mode, step = args
    need(tuple(args) in sweep(), "scenario")
    design = {"contact": LOW, "isolated": ISOLATED}.get(mode, NORMAL)
    rows = [
        "* Lever / lamp loaded relay",
        f"V12 v12 0 {rail}",
        f"V5 v5 0 {logic}",
        "V3 v3 0 3",
        "Vref ref 0 2.5",
    ]
    rows.extend(
        [
            stimulus("rwire", [x[1] for x in EVENTS]),
            stimulus("ext", [x[2] for x in EVENTS]),
            stimulus("ntc", [1e4 * exp(3950 * (1 / (273.15 + x[3]) - 1 / 298.15)) for x in EVENTS]),
            "Vm lever adapt 0",
            "Badapt adapt ext i=v(adapt,ext)/v(rwire)",
        ]
    )
    for i, (p, q) in enumerate(
        (
            ("v12", "lever"),
            ("lever", "sense"),
            ("sense", "0"),
            ("v5", "low"),
            ("low", "0"),
            ("v5", "high"),
            ("high", "0"),
            ("v5", "brake"),
        ),
        1,
    ):
        rows.append(f"R{i} {p} {q} {(f.values(design) + (11500,))[i - 1]}")
    rows.extend(
        [
            "Slo brake 0 low sense cmp",
            "Shi brake 0 sense high cmp",
            ".model cmp sw(Ron=50 Roff=1g Vt=0 Vh=.0001)",
            "Cbrake brake 0 5p",
            "Bsel sel 0 v=v(brake)-v(v5)/2",
        ]
    )
    pins = graph["U3"]["nets"]
    high, low = pins[0], pins[2]
    if mode == "swap":
        low, high = high, low
    rows.extend(
        [
            f"Sdim {high} ctrl sel 0 mux",
            f"Stail {low} ctrl 0 sel mux",
            ".model mux sw(Ron=5 Roff=1g Vt=0 Vh=.001)",
            "Rpull ctrl ref 50000",
            "Cctrl ctrl 0 10p",
        ]
    )
    for ref in ("R9", "R11", "R12", "R13", "R14", "TH1"):
        if ref not in graph:
            continue
        item = graph[ref]
        p, q = [x if x != "GND" else "0" for x in item["nets"]]
        if ref == "TH1":
            rows.append(f"Bth {p} {q} i=v({p},{q})/v(ntc)")
        else:
            rows.append(f"{ref} {p} {q} {r.OHMS[item['mpn']]}")
    shunt = 1 if mode == "shunt" else r.SENSE[graph["R10"]["mpn"]]
    need(s.FIXED["L1"][0] == "SDR0604-331KL", "inductor")
    rows.extend(
        [
            f"R10 v12 i_led {shunt}",
            f"Vk i_led junction {lamp - 0.4}",
            "Rled junction led_k 2",
            "Rdcr led_k coil 2.25",
            "L1 coil swl 330u ic=.05",
            "Bdiode swl v12 i=max(v(swl,v12)-.4,0)*25",
            "Bratio ratio 0 v=max(.15,min(v(ctrl)/2.5,1))",
        ]
    )
    error = ".1*v(ratio)-v(v12,i_led)"
    if mode == "scaled":
        error = "(" + error + ")/v(ratio)"
    rows.extend(
        [
            "Bcontrol err 0 v=" + error,
            "Ssw swl 0 err 0 relay",
            ".model relay sw(Ron=.25 Roff=100meg Vt=0 Vh=.02)",
            ".options reltol=1e-5 abstol=1e-10 vntol=1e-7 trtol=1 method=gear",
            ".control",
            "set numdgt=15",
            "set wr_singlescale",
            "set wr_vecnames",
            f"tran {step}n {len(EVENTS) * DT}u 0 {step}n uic",
            "wrdata data.tsv " + " ".join(COLS[1:]),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii")
