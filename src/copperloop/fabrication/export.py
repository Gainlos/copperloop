"""Regenerate trusted projects, save after DRC and plot the result in a private folder."""

import json
from hashlib import sha256

from ..assembly.verify import PCB
from ..board import kicad
from ..design import contract, controls, physical, render
from ..design.grade import hashes
from ..expansion import physical as extension
from ..expansion import study as additions
from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..stress import study as stress
from ..stress.brief import STRESS
from ..suite.pack import require
from ..trial import kicad_version

TASKS = {**contract.TASKS, "D05": STRESS, "P01": None}
PROTOCOL = "copperloop-fabrication-1"
LAYERS = {
    "F_Cu": ("Copper,L1,Top", "Positive"),
    "B_Cu": ("Copper,L2,Bot", "Positive"),
    "F_Mask": ("Soldermask,Top", "Negative"),
    "B_Mask": ("Soldermask,Bot", "Negative"),
    "Edge_Cuts": ("Profile,NP", None),
    "PTH-drl": ("Plated,1,2,PTH,Drill", "Positive"),
}


def specimens():
    samples = [
        (r["task"], r["arm"], r["design"])
        for r in controls.plan()["trials"] + stress.plan()["trials"]
    ]
    samples.extend(("P01", key, data) for key, data in additions.selected().items())
    return samples


def decode(key, raw):
    return extension.parse(raw) if key == "P01" else contract.decode(raw)


def expected(key, data):
    return extension.design(data) if key == "P01" else data


def render_plots(project):
    folder = project / "cam"
    folder.mkdir()
    kicad(
        "pcb",
        "export",
        "gerbers",
        "--no-protel-ext",
        "-l",
        "F.Cu,B.Cu,F.Mask,B.Mask,Edge.Cuts",
        "-o",
        "cam/",
        PCB,
        cwd=project,
    )
    kicad("pcb", "export", "drill", "--format", "gerber", "-o", "cam/", PCB, cwd=project)
    return {
        name: (folder / f"submission-{name}.gbr").read_text(encoding="ascii") for name in LAYERS
    }


def run_one(task, raw, out):
    out.mkdir(parents=True, exist_ok=False)
    record = dict(task=task, submitted_sha256=sha256(raw).hexdigest())
    try:
        design = decode(task, raw)
        project = out / "project"
        project.mkdir()
        (out / "submission.json").write_bytes(raw)
        if task == "P01":
            extension.create(design, project)
        else:
            render.create(TASKS[task], design, project)
        physical.execute(project)
        board = project / PCB
        saved = sha256(board.read_bytes()).hexdigest()
        result = physical.reports(project)
        render_plots(project)
        require(sha256(board.read_bytes()).hexdigest() == saved, "Saved board changed during plot")
        record.update(status="plotted", saved_sha256=saved, reports=result)
    except InvalidArtifact as exc:
        record.update(status="invalid_artifact", reason=str(exc))
    except (RuntimeError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        record.update(status="runtime_error", reason=type(exc).__name__)
    record["artifacts"] = hashes(out)
    write_json(out / "grade.json", record)
    return record


def version():
    version = kicad_version()
    require(version == "10.0.8", "Fabrication profile requires KiCad 10.0.8")
    return version


def generate(out):
    manifest = dict(protocol=PROTOCOL, kicad=version(), trials=[])
    out.mkdir(exist_ok=False, parents=True)
    for task, arm, design in specimens():
        payload = (json.dumps(design, indent=2) + "\n").encode()
        record = run_one(task, payload, out / task / arm)
        manifest["trials"].append(dict(arm=arm, **record))
        print(task, arm, record["status"], record.get("reason", ""), flush=True)
    write_json(out / "manifest.json", manifest)
    return int(any(r["status"] == "runtime_error" for r in manifest["trials"]))
