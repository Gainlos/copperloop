"""Two-way ARM / branch model exercise in a read-only, disconnected worker."""

import argparse
import json
import tempfile
from pathlib import Path

from ci import pcba_hub as hub
from ci import pcba_public_controls as public
from ci.pcba_dock import BASE, limited
from copperloop.blind.workorder import digest, parse
from copperloop.hubeco import runner as design
from copperloop.interlock import signals
from copperloop.revision import core
from copperloop.transferlab.contract import need


def run(project, reverse):
    row, _ = hub.context()
    root = Path(__file__).resolve().parents[1]
    archive = root / "docs/evaluation"
    local = design.load(archive / "v81")["measured"]
    files = core._read_snapshot(project, local["summary"]["files"])
    source = Path(signals.__file__).parent
    code = {f: (source / f).read_bytes() for f in ("guest.py", "model.py")}
    code.update({k: (hub.SRC / k).read_bytes() for k in ("exercise.py", "vectors.py")})
    code.update({k: files[k] for k in ("hub.c", "hub.h")})
    data = dict(reverse=reverse, curves=signals.curves(archive / "v84"))
    payload = public.bundle(
        {k: (v, 0o644) for k, v in {**code, "input.json": json.dumps(data).encode()}.items()}
    )
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        need(docker.image(hub.IMAGE)["Id"] == hub.IMAGE, "image pin")
        raw = limited(docker, row["contract"], hub.IMAGE, BASE + "python3 -IB guest.py", payload)
    result = parse(raw)
    need(result["code"] == local["controller"]["text"], "changed program")
    return dict(guest={k: digest(v) for k, v in code.items()}, **result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--reverse", action="store_true")
    args = p.parse_args()
    core._fresh(args.out, (args.project, Path(__file__).resolve().parents[1] / "docs"))
    core._write_record(args.out, run(args.project, args.reverse))
