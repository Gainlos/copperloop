"""Export one-shot functional tasks with separate participant and verifier environments."""

import json
import re
from hashlib import sha256
from pathlib import Path

from .assembly import runner as assembly
from .assembly.verify import BOM, PCB, SCH
from .design import contract as design
from .design import solver as synthesis
from .firmware import spec as firmware
from .functional import runner as circuit
from .functional.controls import propose
from .functional.fixture import render
from .functional.grade import write_json
from .functional.spec import TASKS
from .indicator import layout, study
from .indicator import runner as indicator
from .receivers import runner as receivers
from .receivers import solver as selection
from .receivers.spec import BOARDS
from .sense import runner as sense
from .sense.brief import TASKS as SENSE
from .sense.solver import solve
from .stress.brief import STRESS

INPUTS = {
    "indicator": ["patch.json"],
    "firmware": ["design.json", "firmware.hex"],
    "circuit": [PCB],
    "assembly": [PCB, SCH, BOM],
    "sense": ["changes.json"],
    "design": ["design.json"],
    "receivers": ["changes.json"],
}
TRACKS = {
    "indicator": indicator.ORDERS,
    "firmware": {firmware.KEY: firmware.BOARD},
    "circuit": TASKS,
    "assembly": TASKS,
    "sense": SENSE,
    "design": {**design.TASKS, STRESS.key: STRESS},
    "receivers": BOARDS,
}


# Keep the versioned registry fixed. Pilot tasks use the same isolation protocol.
EXPORTS = {**TRACKS, "replacement": {"K01": "K01"}, "expansion": {"P01": "P01"}}
ARTIFACTS = {**INPUTS, "replacement": ["bom.csv", "placements.csv"], "expansion": ["patch.json"]}


def arguments(cmd):
    p = cmd.add_parser(
        "harbor", help="Export a one-shot functional task for a separate Harbor verifier"
    )
    p.add_argument("track", choices=ARTIFACTS)
    p.add_argument("task", choices=sorted({k for tasks in EXPORTS.values() for k in tasks}))
    p.add_argument("--demos", type=Path, default=Path("/usr/share/kicad/demos"))
    p.add_argument("--verifier-image", default="copperloop:development")
    p.add_argument(
        "--with-oracle",
        action="store_true",
        help="Add separate known-good control files for a private smoke test",
    )
    p.add_argument("--out", type=Path, required=True)


def _public(track, task, root, folder):
    if track == "replacement":
        from .replacement import grade
        from .replacement import study as supply

        grade.export(root, folder, supply.assignment("unchanged"))
    elif track == "expansion":
        from .expansion.runner import export

        export(folder)
    elif track == "firmware":
        firmware.export(folder)
    elif track == "design":
        design.export(task, folder)
    elif track == "indicator":
        indicator.export(task, root, folder)
    elif track == "receivers":
        receivers.export(task, root, folder)
    elif track == "sense":
        sense.export(task, root, folder)
    elif track == "assembly":
        assembly.export(task, folder)
    else:
        circuit.export(task, folder)


def _oracle(track, task, folder):
    if track == "assembly":
        assembly.submit(task, folder, *assembly.design(task, "joint"))
    else:
        folder.mkdir()
        if track in ("design", "firmware"):
            if track == "firmware":
                (folder / "firmware.hex").write_bytes(
                    (firmware.ROOT / "persistent.hex").read_bytes()
                )
            choices, _ = synthesis.solve(task)
            write_json(folder / "design.json", choices["joint"])
        elif track == "replacement":
            from .replacement import assembly as production
            from .replacement import study as supply

            production.write(folder, supply.controls()["joint"])
        elif track == "expansion":
            from .expansion.study import selected

            write_json(folder / "patch.json", selected()["joint"])
        elif track == "indicator":
            public = folder.parent / "environment/public"
            board = public / json.loads((public / "requirements.json").read_bytes())["pcb"]
            choices, _ = study.proposals(task, layout.scene(board))
            write_json(folder / "patch.json", choices["joint"])
        elif track == "receivers":
            choices = selection.solve(task, "joint")
            write_json(
                folder / "changes.json",
                {k: v for k, v in choices.items() if v != task.circuit.initial[k]},
            )
        elif track == "circuit":
            (folder / PCB).write_bytes(render(task, propose(task, "robust")))
        else:
            write_json(folder / "changes.json", solve(task, "robust"))
    script = folder / "solve.sh"
    script.write_text(
        "#!/bin/sh\nset -eu\ncd /solution\n"
        + "".join(f"cp {name} /work/{name}\n" for name in ARTIFACTS[track]),
        encoding="utf8",
    )
    script.chmod(0o755)


def _script(track, key):
    submission = (
        "/work"
        if track in ("assembly", "firmware", "replacement")
        else "/work/" + ARTIFACTS[track][0]
    )
    return f"""#!/bin/sh
set -eu
logs=/logs/verifier
mkdir -p "$logs"
scratch=$(mktemp -d)
rc=0
copperloop {track} grade {key} {submission} --out "$scratch/result" || rc=$?
if [ -f "$scratch/result/grade.json" ]; then
    cp "$scratch/result/grade.json" "$logs/grade.json"
else
    exit 2
fi
case "$rc" in
    0) printf '1\\n' > "$logs/reward.txt" ;;
    1) printf '0\\n' > "$logs/reward.txt" ;;
    *) exit "$rc" ;;
esac
"""


def bundle(track, key, root, image, out, *, oracle=False):
    tasks = EXPORTS.get(track, {})
    if track not in ARTIFACTS or key not in tasks:
        raise ValueError("Task and track do not match")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9_.-]+|@sha256:[a-f0-9]{64})", image):
        raise ValueError("Specify one tagged or digest-pinned local verifier image")
    if track == "sense" and out.resolve().is_relative_to((root / "stickhub").resolve()):
        raise ValueError("Keep the source project read-only")
    task = tasks[key]
    if track == "replacement":
        from .replacement.grade import separate

        separate(root, out)
    if track == "indicator" and out.resolve().is_relative_to(
        (root / task.project.family).resolve()
    ):
        raise ValueError("Keep the source project read-only")
    if track == "receivers" and out.resolve().is_relative_to((root / task.family).resolve()):
        raise ValueError("Keep the source project read-only")
    out.mkdir(parents=True, exist_ok=False)
    env = out / "environment"
    tests = out / "tests"
    public = env / "public"
    tests.mkdir()
    _public(track, task, root, public)
    instruction = (public / "instruction.md").read_text(encoding="utf8")
    (out / "instruction.md").write_text(
        instruction + "\nThe working directory is /work.\n", encoding="utf8"
    )
    files = ["/work/" + name for name in ARTIFACTS[track]]
    (out / "task.toml").write_text(
        f"""schema_version = "1.4"
artifacts = {json.dumps(files)}

[task]
name = "copperloop/{track}-{key.lower()}"

[metadata]
category = "eda"
protocol = "functional-one-shot-1"

[agent]
timeout_sec = 300.0

[environment]
cpus = 2
memory_mb = 2048

[verifier]
environment_mode = "separate"
timeout_sec = 180.0
""",
        encoding="utf8",
    )
    for context in (env, tests):
        (context / "docker-compose.yaml").write_text(
            "services:\n  main:\n    network_mode: none\n", encoding="utf8"
        )
    (env / "Dockerfile").write_text(
        "FROM python:3.14-slim\nWORKDIR /work\nCOPY public/ /work/\n", encoding="utf8"
    )
    (tests / "Dockerfile").write_text(
        f"FROM {image}\nUSER root\nWORKDIR /tests\nCOPY test.sh /tests/test.sh\n"
        'RUN chmod +x /tests/test.sh\nENTRYPOINT []\nCMD ["sleep", "infinity"]\n',
        encoding="utf8",
    )
    script = tests / "test.sh"
    script.write_text(_script(track, key), encoding="utf8")
    script.chmod(0o755)
    if oracle:
        _oracle(track, task, out / "solution")
    write_json(
        out / "bundle.json",
        dict(
            track=track,
            task=key,
            verifier=image,
            oracle=oracle,
            artifacts=files,
            public={
                p.relative_to(public).as_posix(): sha256(p.read_bytes()).hexdigest()
                for p in sorted(public.rglob("*"))
                if p.is_file()
            },
        ),
    )


def main(args):
    bundle(
        args.track, args.task, args.demos, args.verifier_image, args.out, oracle=args.with_oracle
    )
    return 0
