"""The same four compiled controllers on two independently delivered D02 front ends."""

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

from ..design import solver
from ..functional.grade import engines, write_json
from .grade import DESIGN, PROGRAM, evaluate
from .spec import BOARD, KEY, POLICIES, PROTOCOL, ROOT, public

HARDWARE = ("joint", "alternate")
FAULTS = ("blank", "link", "unsupported", "loop")


def scalar(policy, adc, state):
    active = state & 1
    if policy == "constant":
        return 0
    if policy == "threshold":
        return int(adc >= 512)
    if policy == "hysteresis":
        return int(adc > 310) if active else int(adc >= 710)
    if policy != "persistent":
        raise ValueError("Unknown controller control")
    request = int(adc > 310) if active else int(adc >= 710)
    if request == active:
        return active
    return request if state >> 1 >= 2 else state + 2


def code(label):
    if label == "loop":
        # A local self-loop with an unreachable return verifies the per-tick budget.
        return b"6f00000067800000\n"
    if label == "unsupported":
        return b"0000000067800000\n"
    if label not in POLICIES:
        raise ValueError("Unknown firmware control")
    return (ROOT / (label + ".hex")).read_bytes()


def plan():
    boards, _ = solver.solve(BOARD)
    controls = [(hw, sw) for hw in HARDWARE for sw in POLICIES]
    controls.extend(
        [("blank", "constant"), ("link", "persistent"), ("joint", "unsupported"), ("joint", "loop")]
    )
    return dict(
        protocol=PROTOCOL,
        task=KEY,
        models=0,
        requirements_sha256=sha256(json.dumps(public(), sort_keys=True).encode()).hexdigest(),
        source_sha256={p: sha256((ROOT / (p + ".c")).read_bytes()).hexdigest() for p in POLICIES},
        trials=[
            dict(
                board=hw,
                controller=sw,
                design=boards[hw],
                program_sha256=sha256(code(sw)).hexdigest(),
                control=hw in HARDWARE and sw in POLICIES,
            )
            for hw, sw in controls
        ],
    )


def deliver(folder, row):
    folder.mkdir(parents=True, exist_ok=False)
    write_json(folder / DESIGN, row["design"])
    (folder / PROGRAM).write_bytes(code(row["controller"]))


def run(out, workers):
    versions = engines()
    study = plan()
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "plan.json", dict(**study, engines=versions))

    def trial(row):
        folder = out / row["board"] / row["controller"]
        deliver(folder / "input", row)
        report = evaluate(folder / "input", folder / "evidence", versions=versions)
        print(
            row["board"], row["controller"], report["status"], report.get("reason", ""), flush=True
        )
        return report["status"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(trial, study["trials"]))
    return 2 if "runtime_error" in statuses else 0
