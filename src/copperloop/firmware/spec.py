"""Public pulse trains and the controller ABI. Each scenario starts from low and state zero."""

from dataclasses import asdict, dataclass
from pathlib import Path

from ..design.contract import TASKS
from ..functional.grade import write_json
from .cpu import MAX_WORDS, STEPS

PROTOCOL = "copperloop-controller-1"
KEY = "W01"
BOARD = TASKS["D02"]
REFERENCE = 3.3
PHASES = (50, 175)
PERIOD = 250
LOADS = (100000, 1000000)
LOW = 1000
HIGH = 2600
END = 20000
POLICIES = ("constant", "threshold", "hysteresis", "persistent")
ROOT = Path(__file__).with_name("controls")


@dataclass(frozen=True)
class Stimulus:
    name: str
    transitions_us: tuple[int, ...]
    valid_edges_us: tuple[int, ...]


TRACES = (
    Stimulus("ordinary", (2000, 10500), (2000, 10500)),
    Stimulus("reject_high", (1000, 2250, 6500, 7750, 12000, 13250), ()),
    Stimulus("reject_low", (1000, 6500, 7750, 13500), (1000, 13500)),
    Stimulus(
        "two_presses",
        (1000, 1100, 1250, 5000, 5150, 5350, 9500, 9800, 10000, 14500, 14600, 14800),
        (1250, 5350, 10000, 14800),
    ),
)


def public():
    return dict(
        protocol=PROTOCOL,
        task=KEY,
        board=BOARD.public(),
        stimulus=[asdict(t) for t in TRACES],
        reference_volts=REFERENCE,
        sample_period_us=PERIOD,
        phase_us=PHASES,
        loads_ohm=LOADS,
        stop_us=END,
        latency_us=[LOW, HIGH],
        max_words=MAX_WORDS,
        instructions_per_tick=STEPS,
    )


def export(out):
    out.mkdir(parents=True, exist_ok=False)
    from ..design.contract import BLANK

    write_json(out / "requirements.json", public())
    write_json(out / "design.json", BLANK)
    (out / "firmware.hex").write_bytes((ROOT / "constant.hex").read_bytes())
    docs = Path(__file__).with_name("instruction.md").read_text(encoding="utf8")
    circuit = Path(__file__).parents[1] / "design/instruction.md"
    (out / "instruction.md").write_text(
        docs
        + "\n\n## Circuit portion\n\n"
        + circuit.read_text(encoding="utf8")
        .replace("Submit only `design.json`.", "Use `design.json` for the circuit.")
        .replace("in `requirements.json`", "in the board field of `requirements.json`"),
        encoding="utf8",
    )
