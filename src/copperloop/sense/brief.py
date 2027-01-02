"""Explicit hypothetical bench requirements, independent of the product's specifications."""

from dataclasses import asdict

from ..functional.spec import Check, Scenario, Task, part, si, voltage

PROTOCOL = "copperloop-sense-1"
PROJECT = "400574d7a004df725120fafb1ac5af534477cd25ce9115236aae81578f69283c"
SOURCE = {
    "family": "stickhub",
    "board": "stickhub/StickHub.kicad_pcb",
    "hashes": {
        ".kicad_pcb": "cee5a90f8803791cc55498d2576ed1f3416060d37701a02d4ec2937073c76051",
        ".kicad_pro": "6aab11fbfb87800e24865f043716eb881e06b7ba6f20aac97192098e6afbd1b7",
    },
}
RESISTORS = "4.7k 6.8k 8.2k 10k 12k 15k 18k 22k 27k 33k 39k 47k 56k 68k 82k 100k"
CAPACITORS = "4.7n 6.8n 10n 15n 22n 27n 33n 47n 56n 68n 82n 100n 150n 220n"
PARTS = (
    part("R1", "VIN", "OUT", "10k", RESISTORS),
    part("R2", "OUT", "GND", "100k", RESISTORS),
    part("C2", "OUT", "GND", "100n", CAPACITORS),
)
TASKS = {
    task.key: task
    for task in (
        Task(
            "N01",
            "Retarget the VBUS monitor for a 3.3 V receiver. Filter a startup glitch, limit settled current and meet assertion and release deadlines.",
            PARTS,
            (
                Scenario(
                    "assert",
                    0,
                    4.75,
                    0,
                    330000,
                    0,
                    (voltage(1800, 2.30, 3.28), voltage(5000, 2.6, 3.28)),
                ),
                Scenario(
                    "quiescent",
                    5.25,
                    5.25,
                    0,
                    1e6,
                    0,
                    (voltage(200, 2.6, 3.28), Check("isupply", 200, 0, 0.0002)),
                ),
                Scenario("glitch", 0, 5.25, 120, 1e6, 0, (voltage(120, 0, 0.65),)),
                Scenario("release", 5.25, 0, 0, 1e6, 0, (voltage(2400, 0, 0.40),)),
            ),
        ),
        Task(
            "N02",
            "Use a lower-voltage sense interface with a smaller DC current limit and faster release. Reject the specified narrow pulse.",
            PARTS,
            (
                Scenario(
                    "assert",
                    0,
                    4.75,
                    0,
                    330000,
                    0,
                    (voltage(1100, 1.26, 1.80), voltage(5000, 1.36, 1.80)),
                ),
                Scenario(
                    "quiescent",
                    5.25,
                    5.25,
                    0,
                    1e6,
                    0,
                    (voltage(200, 1.36, 1.8), Check("isupply", 200, 0, 0.0001)),
                ),
                Scenario("glitch", 0, 5.25, 40, 1e6, 0, (voltage(40, 0, 0.24),)),
                Scenario("release", 5.25, 0, 0, 1e6, 0, (voltage(1000, 0, 0.20),)),
            ),
        ),
    )
}


def work_order(task):
    return dict(
        protocol=PROTOCOL,
        case=task.key,
        brief=task.brief,
        project_sha256=PROJECT,
        scope="At U1 pin 41, replace the IC pin by the exact test load. Only passive parts touching that pin's net may change. The rail is an ideal driven source, ground is the return. Other board loads and parasitics are outside this test.",
        conditions=task.public()["conditions"],
        scenarios=[asdict(s) for s in task.scenarios],
        stock={
            kind: {label: si(label) for label in labels.split()}
            for kind, labels in (("R", RESISTORS), ("C", CAPACITORS))
        },
        tolerance={"R": 0.01, "C": 0.10},
        submission="Submit changes.json containing one JSON object mapping only changed references to exact catalogue labels. Empty changes preserve the original design. No other input is read.",
    )
