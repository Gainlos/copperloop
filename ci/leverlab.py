"""Only reads the public participant materials and generates passive test decks."""

import argparse
import gzip
import io
import json
import tempfile
import zipfile
from pathlib import Path

from ci import pcba_public as source
from ci import pcba_public_controls as public
from ci.pcba_dock import BASE, limited
from ci.pcba_hub import IMAGE
from copperloop.blind.workorder import canonical, digest
from copperloop.blindprobe import audit
from copperloop.leverlab import fixture as f
from copperloop.leverlab import spice
from copperloop.transferlab.contract import need


def context():
    root = Path(__file__).resolve().parents[1]
    audit.protocol(root / "docs/evaluation/v87")
    meta = json.loads(source.snapshot_file("meta.json", "", 65536, False))
    need(meta["cardData"]["license"] == "cc-by-4.0" and meta["gated"] is False, "terms")
    inventory = json.loads((root / "docs/evaluation/external/inventory.json").read_bytes())
    (row,) = [r for r in inventory["archives"] if r["file"] == "tasks/" + f.TASK + ".zip"]
    need(row["sha256"] == f.ZIP and inventory["revision"] == source.REVISION, "snapshot")
    with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as archive:
        env = public.stage(archive, f.TASK, "environment")
        need(digest(public.bundle(env)) == f.CONTEXT, "environment")
        visible = {k[6:]: v[0] for k, v in env.items() if k.startswith("given/")}
        visible["instruction.md"] = archive.read(f.TASK + "/instruction.md")
        need(len(visible) == 14, "participant files")
    return row, visible


def guest():
    row, _ = context()
    package = public.bundle(
        {Path(m.__file__).name: (Path(m.__file__).read_bytes(), 0o644) for m in (f, spice)}
    )
    with tempfile.TemporaryDirectory() as tmp:
        docker = public.Docker(Path(tmp))
        need(docker.image(IMAGE)["Id"] == IMAGE, "image")
        result = limited(docker, row["contract"], IMAGE, BASE + "python3 -IB spice.py", package)
    return json.loads(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    raw = canonical(guest())
    with args.out.open("xb") as stream:
        stream.write(gzip.compress(raw, mtime=0))
    print(digest(raw))
