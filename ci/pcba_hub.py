"""Run only our controller, using the pinned public compiler in a confined guest."""

import argparse
import io
import json
import tempfile
import zipfile
from pathlib import Path

from ci import pcba_public as source
from ci import pcba_public_controls as public
from ci.pcba_dock import BASE, limited
from copperloop.hub import exercise

TASK = "dw-hub-v2.0-upgrade"
ZIP = "460f3b28584f1be9b334452374fa305d28200ad1055c4a5c877951e262006392"
CONTEXT = "86460244d15a8cc6a37a2fc44de2144534329cf8bd9c509bd5461bc562dfb778"
IMAGE = "sha256:e773ec58269cdc98a8619f0a6065c7a107f05c910ca362e249a42c8261ee1803"
SRC = Path(exercise.__file__).parent
GUEST = (
    BASE
    + """
python3 -IB exercise.py --guest
"""
)


def context():
    (row,) = [r for r in source.inventory()["archives"] if r["file"] == "tasks/" + TASK + ".zip"]
    meta = json.loads(source.snapshot_file("meta.json", "", 65536, False))
    source.require(meta["cardData"]["license"] == "cc-by-4.0" and meta["gated"] is False, "terms")
    source.require(row["sha256"] == ZIP, "zip pin")
    with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as archive:
        environment = public.stage(archive, TASK, "environment")
        source.require(source.digest(public.bundle(environment)) == CONTEXT, "build pin")
        data = {name[6:]: v[0] for name, v in environment.items() if name.startswith("given/")}
        data["instruction.md"] = archive.read(TASK + "/instruction.md")
        source.require(len(data) == 24, "visible input")
    return row, data


def run():
    row, visible = context()
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        source.require(docker.image(IMAGE)["Id"] == IMAGE, "image")
        package = public.bundle({k: ((SRC / k).read_bytes(), 0o644) for k in exercise.FILES})
        measured = json.loads(limited(docker, row["contract"], IMAGE, GUEST, package))
    return dict(
        task=TASK,
        revision=source.REVISION,
        archive=ZIP,
        context=CONTEXT,
        image=IMAGE,
        input={k: source.digest(v) for k, v in visible.items()},
        report=measured,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    doc = run()
    with args.out.open("x") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
