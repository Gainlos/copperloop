"""Repeat a fixed set of operating points without access to the scorer."""

import argparse
import gzip
import tempfile
from pathlib import Path

from ci import leverlab as kit
from copperloop.blind.workorder import canonical, digest, parse
from copperloop.netwindow import bench


def capture(jobs):
    row, _ = kit.context()
    files = {Path(m.__file__).name: (Path(m.__file__).read_bytes(), 0o644) for m in (bench, kit.f)}
    files["jobs.json"] = (canonical(jobs), 0o644)
    with tempfile.TemporaryDirectory() as tmp:
        docker = kit.public.Docker(Path(tmp))
        if docker.image(kit.IMAGE)["Id"] != kit.IMAGE:
            raise ValueError("image")
        package = kit.public.bundle(files)
        data = kit.limited(
            docker, row["contract"], kit.IMAGE, kit.BASE + "python3 -IB bench.py", package
        )
    return parse(data)


def save(jobs, out):
    data = canonical(capture(jobs))
    with out.open("xb") as stream:
        stream.write(gzip.compress(data, mtime=0))
    print(digest(data))


if __name__ == "__main__":
    from copperloop.netwindow import runner

    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("out", type=Path)
    args = cmd.parse_args()
    root = Path(__file__).resolve().parents[1] / "docs/evaluation/v104"
    save(runner.load(root)[0]["jobs"], args.out)
