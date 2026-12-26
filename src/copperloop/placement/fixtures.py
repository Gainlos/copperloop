"""Held-out projects and paired briefs. Dimensions in mm, area in mm²."""

from dataclasses import replace

from .dataset import TRADE, Link, Task

USB = Task(
    "X1",
    "RP2040 · USB 与指示灯",
    "联合放置 USB 串联电阻及指示灯支路。",
    (109, 100.3, 125.5, 110),
    (
        ("R1", 110.5, 107, 0),
        ("R2", 110.5, 108, 0),
        ("R6", 113, 108.75, 0),
        ("D1", 113.25, 103.75, 180),
    ),
    (
        Link("R1.2", "U2.47", 4.6, 6),
        Link("R2.2", "U2.46", 4.6, 6),
        Link("R6.1", "U2.37", 3.5, 5),
        Link("D1.2", "R6.2", 3, 4),
    ),
    board="rp2040",
    edge_mm=0.3,
)
POWER = Task(
    "X3",
    "ORBIT · 充电与稳压",
    "联合放置充电指示与配置元件及稳压器反馈和状态支路。",
    (155, 80, 169, 96),
    (
        ("R3", 157, 80.95, 0),
        ("R1", 161, 80.95, 180),
        ("D1", 165, 80.95, 0),
        ("R6", 166, 85, 0),
        ("R7", 166, 87, 180),
        ("R8", 166, 89, 0),
    ),
    (
        Link("R3.2", "U1.5", 3.5, 5),
        Link("D1.1", "U1.1", 3.5, 5),
        Link("R1.2", "D1.2", 4, 5),
        Link("R6.2", "U15.5", 4.5, 6),
        Link("R7.2", "U15.4", 6.5, 12),
        Link("R8.1", "R7.2", 3.5, 12),
    ),
    board="orbit",
)
CIRCUITS = {
    "rp2040": {"usb": ["R1", "R2"], "indicator": ["R6", "D1"]},
    "orbit": {"charger": ["R3", "R1", "D1"], "regulator": ["R6", "R7", "R8"]},
}
RANGES = {
    "rp2040": dict(area=[70, 24], gap=[0, 5], wire=[21, 9], crowded=[10, 0]),
    "orbit": dict(area=[130, 60], gap=[0, 5], wire=[33, 16], crowded=[10, 0]),
}

HOLDOUT = {}
PEERS = {}
for base, peer in ((USB, "X2"), (POWER, "X4")):
    PEERS.update({base.id: peer, peer: base.id})
    for key, profile, label in ((base.id, "compact", "紧凑"), (peer, "separate", "隔离")):
        HOLDOUT[key] = replace(
            base,
            id=key,
            profile=profile,
            title=f"{base.title} · {label}",
            prompt=base.prompt + f"在满足硬约束的前提下优先考虑{label}。",
        )
BRIEFS = TRADE | HOLDOUT
