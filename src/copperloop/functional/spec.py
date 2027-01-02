"""Public work orders and bounded passive-component catalogue. All values use SI."""

from dataclasses import asdict, dataclass
from itertools import product


@dataclass(frozen=True)
class Part:
    ref: str
    a: str
    b: str
    stock: tuple[str, ...]
    start: str


@dataclass(frozen=True)
class Check:
    signal: str
    us: int
    low: float
    high: float


@dataclass(frozen=True)
class Scenario:
    key: str
    dc: float
    level: float
    width_us: int
    load_ohm: float
    sink_a: float
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Task:
    key: str
    brief: str
    parts: tuple[Part, ...]
    scenarios: tuple[Scenario, ...]

    @property
    def initial(self):
        return {p.ref: p.start for p in self.parts}

    def public(self):
        return {
            **asdict(self),
            "protocol": PROTOCOL,
            "catalogue": {
                label: {"si": si(label), "tolerance": tolerance(part.ref)}
                for part in self.parts
                for label in part.stock
            },
            "conditions": (
                "VIN begins at dc volts. At t=0 it ramps to level over 1 us. "
                "If width_us > 0, at t=width_us it ramps back over 1 us. "
                "A load_ohm resistor connects OUT to GND. An extra OUT-to-GND "
                "current sink ramps from zero to sink_a over the same pulse. "
                "vout is in V and isupply is current delivered by VIN in A. "
                "Times are in us relative to the start of the rising or falling stimulus. "
                "Each inclusive interval must hold at nominal and all independent "
                "component tolerance endpoints. Loads and stimuli are exact."
            ),
        }

    def validate(self, choices):
        if not isinstance(choices, dict) or choices.keys() != self.initial.keys():
            raise ValueError("Provide each component reference exactly once")
        for part in self.parts:
            if choices[part.ref] not in part.stock:
                raise ValueError(f"{part.ref} value outside catalogue")


PROTOCOL = "copperloop-passive-2"


def si(label):
    factors = {"R": 1.0, "k": 1e3, "n": 1e-9, "u": 1e-6}
    return float(label[:-1]) * factors[label[-1]]


def tolerance(ref):
    return {"R": 0.01, "C": 0.10}[ref[0]]


def corners(task):
    """Use every independent extreme, plus nominal. These are not independent tasks."""
    yield "nominal", {p.ref: 1.0 for p in task.parts}
    for signs in product((-1, 1), repeat=len(task.parts)):
        yield (
            "".join("+" if s > 0 else "-" for s in signs),
            {p.ref: 1 + s * tolerance(p.ref) for p, s in zip(task.parts, signs, strict=True)},
        )


def voltage(us, low, high):
    return Check("vout", us, low, high)


def part(ref, a, b, start, labels):
    return Part(ref, a, b, tuple(labels.split()), start)


TASKS = {
    t.key: t
    for t in (
        Task(
            "F01",
            "Scale a 5 V sensor to the ADC input range at both loads without exceeding the sensor's current budget.",
            (
                part("R1", "VIN", "OUT", "47k", "2k 4.7k 6.8k 10k 15k 22k 33k 47k"),
                part("R2", "OUT", "GND", "22k", "1k 2.2k 3.3k 4.7k 5.1k 6.8k 10k 15k 22k"),
            ),
            tuple(
                Scenario(
                    name,
                    5,
                    5,
                    0,
                    load,
                    0,
                    (voltage(100, 1.55, 1.75), Check("isupply", 100, 0, 0.00055)),
                )
                for name, load in (("idle", 1e6), ("sampling", 1e5))
            ),
        ),
        Task(
            "F02",
            "Reject a short wake-up glitch but admit a sustained 3.3 V enable within the timing window.",
            (
                part("R1", "VIN", "OUT", "10k", "1k 2.2k 4.7k 6.8k 10k 15k 22k 47k"),
                part("C1", "OUT", "GND", "10n", "10n 22n 47n 68n 100n 150n 220n 470n 1u"),
            ),
            (
                Scenario(
                    "glitch", 0, 3.3, 150, 1e5, 0, (voltage(150, 0, 0.55), voltage(4000, 0, 0.04))
                ),
                Scenario(
                    "enable",
                    0,
                    3.3,
                    0,
                    1e6,
                    0,
                    (voltage(2000, 2.60, 3.05), voltage(5000, 3.15, 3.31)),
                ),
            ),
        ),
        Task(
            "F03",
            "AC couple both pulse edges into a bipolar detector. Limit the tail before the next trigger.",
            (
                part("C1", "VIN", "OUT", "100n", "10n 15n 22n 27n 33n 47n 56n 68n 100n"),
                part("R1", "OUT", "GND", "10k", "2.2k 3.3k 4.7k 6.8k 10k 15k 22k 47k"),
            ),
            tuple(
                Scenario(
                    name,
                    0,
                    3.3,
                    3000,
                    load,
                    0,
                    (
                        voltage(50, 2.45, 3.31),
                        voltage(1000, 0, 0.15),
                        voltage(3050, -3.31, -2.45),
                        voltage(5000, -0.02, 0.02),
                    ),
                )
                for name, load in (("probe", 1e6), ("receiver", 47000))
            ),
        ),
        Task(
            "F04",
            "Buffer a sensor rail against a supply sag and a separate load burst. Meet both hold-up and recovery limits.",
            (
                part("R1", "VIN", "MID", "100R", "100R 220R 330R 470R 680R 1k"),
                part("C1", "MID", "GND", "100n", "100n 220n 470n 1u 2.2u 4.7u"),
                part("R2", "MID", "OUT", "100R", "100R 220R 330R 470R 680R 1k"),
                part("C2", "OUT", "GND", "100n", "100n 220n 470n 1u 2.2u 4.7u"),
            ),
            (
                Scenario(
                    "sag",
                    5,
                    3.5,
                    200,
                    1e5,
                    0,
                    (voltage(200, 4.79, 5), voltage(500, 4.76, 5), voltage(4000, 4.93, 5)),
                ),
                Scenario(
                    "burst", 5, 5, 500, 1e5, 0.0005, (voltage(500, 4.84, 5), voltage(3000, 4.93, 5))
                ),
            ),
        ),
    )
}
