"""Public receiver specifications and private native terminal bindings."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ..functional.spec import Check, Scenario, Task, part, si, voltage
from ..sense.brief import TASKS as ORIGINAL

SOURCES = json.loads(Path(__file__).with_name("sources.json").read_bytes())
PROTOCOL = "copperloop-receivers-1"


@dataclass(frozen=True)
class Branch:
    port: str
    pin: str
    signal: str
    source: str
    series: str
    shunt: str
    extra: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Bench:
    family: str
    circuit: Task
    branches: tuple[Branch, ...]
    sheet: str | None = None
    max_labels: int | None = None

    @property
    def key(self):
        return self.circuit.key

    @property
    def source(self):
        return SOURCES[self.family]

    @property
    def dynamic(self):
        return len(self.branches) == 1

    def public(self):
        task = self.circuit
        inventory = {}
        for p in task.parts:
            position = "series" if "VIN" in (p.a, p.b) else "shunt"
            role = f"{position}_{p.ref[0]}"
            offered = {v: si(v) for v in p.stock}
            if inventory.setdefault(role, offered) != offered:
                raise ValueError("Conflicting catalogues for one public role")
        data = {
            "protocol": PROTOCOL,
            "case": self.key,
            "project_sha256": self.source["digest"],
            "brief": task.brief,
            "ports": [
                {
                    "signal": "vout" if self.dynamic else f"vout{i}",
                    "reference": b.port,
                    "pin": b.pin,
                    "driven_net": b.source,
                }
                for i, b in enumerate(self.branches, 1)
            ],
            "scenarios": [asdict(s) for s in task.scenarios],
            "stock_si": inventory,
            "tolerances": {"R": 0.01, "C": 0.10},
            "max_distinct_final_labels": self.max_labels,
            "conditions": task.public()["conditions"]
            if self.dynamic
            else (
                "Each port is terminated by its own load_ohm resistor to GND. Drive the listed "
                "source nodes at identical dc volts. Ignore external devices, and treat capacitors "
                "as open at DC. Each vout signal is the port voltage in V. isupply is the combined "
                "current delivered to all three branches in A. Check every inclusive interval at "
                "nominal and every independent combination of tolerance endpoints. Count distinct "
                "resistance labels across all six final resistors, including unchanged values."
            ),
        }
        return data


def _triplet(key, brief, labels, refs, starts, supply, loads, windows, limit):
    parts = []
    for i, ((top, bottom), (a, b)) in enumerate(zip(refs, starts, strict=True), 1):
        parts.append(part(top, f"OUT{i}", "VIN", a, labels))
        parts.append(part(bottom, f"OUT{i}", "GND", b, labels))
    checks = tuple(Check(f"vout{i}", 10, lo, hi) for i, (lo, hi) in enumerate(windows, 1)) + (
        Check("isupply", 10, 0, limit),
    )
    return Task(
        key,
        brief,
        tuple(parts),
        tuple(
            Scenario(name, supply, supply, 0, load, 0, checks)
            for name, load in zip(("monitor", "loaded"), loads, strict=True)
        ),
    )


HUB = Bench(
    "stickhub",
    ORIGINAL["N01"],
    (Branch("U1", "41", "Net-(U1-VBUS_SENSE)", "+5V", "R1", "R2", (("C2", "1"),)),),
)
E24 = (
    10,
    11,
    12,
    13,
    15,
    16,
    18,
    20,
    22,
    24,
    27,
    30,
    33,
    36,
    39,
    43,
    47,
    51,
    56,
    62,
    68,
    75,
    82,
    91,
)
ABORT = Bench(
    "kit-dev-coldfire-xilinx_5213",
    Task(
        "N03",
        "Retune the abort input to reject a brief contact pulse and meet assertion and driven-low release deadlines.",
        (
            part(
                "R104",
                "VIN",
                "OUT",
                "1k",
                " ".join([f"{v / 10:g}k" for v in E24] + [f"{v}k" for v in E24 if v <= 33]),
            ),
            part("R105", "OUT", "GND", "20k", " ".join(f"{v}k" for v in (*E24, 100))),
            part(
                "C104",
                "OUT",
                "GND",
                "100n",
                " ".join([f"{v}n" for v in E24 if v >= 22] + [f"{10 * v}n" for v in E24] + ["1u"]),
            ),
        ),
        (
            Scenario(
                "assert",
                0,
                3.15,
                0,
                330000,
                0,
                (voltage(3200, 2.35, 3.15), voltage(5000, 2.62, 3.15)),
            ),
            Scenario(
                "quiescent",
                3.45,
                3.45,
                0,
                1e6,
                0,
                (voltage(100, 2.8, 3.2), Check("isupply", 100, 0, 0.000085)),
            ),
            Scenario("bounce", 0, 3.45, 200, 1e6, 0, (voltage(200, 0, 0.48),)),
            Scenario("release", 3.45, 0, 0, 1e6, 0, (voltage(3500, 0, 0.28),)),
        ),
    ),
    (
        Branch(
            "U101",
            "2",
            "Net-(C104-Pad1)",
            "Net-(ABRT_SW101-Pad1)",
            "R104",
            "R105",
            (("C104", "1"),),
        ),
    ),
)
PIC = Bench(
    "pic_programmer",
    _triplet(
        "N04",
        "Bias three DB9 terminals for test instrumentation with a shared current limit and restricted parts bin.",
        "4.7k 6.8k 8.2k 10k 12k 15k 18k 20k 22k 27k 33k 39k 47k 56k 68k",
        (("R1", "R2"), ("R3", "R4"), ("R5", "R6")),
        (("10k", "10k"),) * 3,
        3.3,
        (1e6, 220000),
        ((1.02, 1.18), (1.54, 1.76), (2.09, 2.31)),
        0.00036,
    ),
    (
        Branch("J1", "3", "/VPP_ON", "Net-(D2-A)", "R1", "R2"),
        Branch("J1", "4", "/PC-DATA-OUT", "Net-(D4-A)", "R3", "R4"),
        Branch("J1", "7", "/PC-CLOCK-OUT", "Net-(D6-A)", "R5", "R6"),
    ),
    max_labels=3,
)
VIDEO = Bench(
    "video",
    _triplet(
        "N05",
        "Set three distinct BNC DC bias levels in a reverse-driven test fixture. Limit combined current and assembly variety.",
        "47R 56R 68R 75R 82R 91R 100R 120R 150R 180R 200R 220R 240R 270R 330R 390R 470R 560R",
        (("R22", "R46"), ("R23", "R45"), ("R24", "R47")),
        (("220R", "75R"),) * 3,
        1.2,
        (10000, 1000),
        ((0.32, 0.40), (0.50, 0.58), (0.68, 0.76)),
        0.014,
    ),
    (
        Branch("P3", "1", "/BLUE_IN", "Net-(C41-Pad2)", "R22", "R46"),
        Branch("P2", "1", "/GREEN_IN", "Net-(C40-Pad2)", "R23", "R45", (("C3", "2"),)),
        Branch("P1", "1", "/RED_IN", "Net-(C39-Pad2)", "R24", "R47", (("C4", "2"),)),
    ),
    sheet="esvideo.kicad_sch",
    max_labels=4,
)
BOARDS = {b.key: b for b in (HUB, ABORT, PIC, VIDEO)}
