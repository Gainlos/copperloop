"""Fresh-board controls, optional structured model submissions, and physical replay."""

from pydantic_ai.exceptions import AgentRunError, ModelHTTPError

from ..eco.runner import write
from ..trial import kicad_version
from .agent import observation, propose
from .fixtures import CASES, MAX_ATTEMPTS, PROTOCOL, controls, export, submit
from .verifier import grade


def measure(before, folder, points):
    folder.mkdir(parents=True)
    path = folder / "submission.kicad_pcb"
    submit(before, path, points)
    result = grade(before, path, folder)
    plane = result.pop("plane")
    trial = dict(proposed=[list(p) for p in points], **result)
    write(folder / "trial.json", trial)
    return plane, trial


def record(case, before, folder, points):
    plane, trial = measure(before, folder, points)
    if case.setdefault("plane", plane) != plane:
        raise ValueError("Reference copper changed between trials")
    return trial


async def run(root, keys, model=None, identifier=None):
    data = dict(protocol=PROTOCOL, kicad=kicad_version(), model=identifier, cases={})
    for key in keys:
        folder = root / key
        board = CASES[key]
        before = export(board, folder)
        case = dict(observation=observation(board), controls={}, attempts=[], failure=None)
        data["cases"][key] = case
        for arm, points in controls():
            t = record(case, before, folder / arm, points)
            case["controls"][arm] = t
            print(key, arm, t["passed"], t["score"], flush=True)
        write(root / "summary.json", data)
        if model is None:
            continue
        for i in range(1, MAX_ATTEMPTS + 1):
            try:
                points, usage = await propose(model, board, case["attempts"])
            except (AgentRunError, ModelHTTPError, TimeoutError) as exc:
                case["failure"] = type(exc).__name__
                print(key, "agent stopped", case["failure"], flush=True)
                write(root / "summary.json", data)
                break
            t = record(case, before, folder / "agent" / f"{i:02d}", points)
            case["attempts"].append(dict(**t, usage=usage))
            print(key, "agent", i, t["passed"], t["score"], flush=True)
            write(root / "summary.json", data)
            if t["passed"]:
                break
    return data


def replay(root, data):
    version = kicad_version()
    if version != data["kicad"]:
        print("Replaying with", version, "instead of", data["kicad"])
    for key, case in data["cases"].items():
        folder = root / key
        before = export(CASES[key], folder)
        trials = list(case["controls"].items()) + [
            (f"agent/{i:02d}", t) for i, t in enumerate(case["attempts"], 1)
        ]
        for arm, t in trials:
            plane, new = measure(before, folder / arm, t["proposed"])
            if plane != case["plane"] or new != {k: v for k, v in t.items() if k != "usage"}:
                raise ValueError(f"KiCad replay mismatch on {key} {arm}")
        print(key, len(trials), "submissions reproduced", flush=True)
    write(root / "summary.json", data)
