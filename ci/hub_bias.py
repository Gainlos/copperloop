"""Isolated time-domain characterisation of the local frozen branch."""

import argparse
import gzip
import json
import tempfile
from pathlib import Path

from copperloop.biaslab import cases, ingest, spice
from copperloop.blind.workorder import canonical, digest
from copperloop.revision import core


def guest(network):
    from ci.pcba_dock import BASE, limited
    from ci.pcba_hub import IMAGE, context
    from ci.pcba_public_controls import Docker, bundle

    row, _ = context()
    payload = bundle(
        {
            "network.json": (json.dumps(network).encode(), 0o644),
            **{
                Path(m.__file__).name: (Path(m.__file__).read_bytes(), 0o644)
                for m in (cases, spice)
            },
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        docker = Docker(Path(tmp))
        cases.demand(docker.image(IMAGE)["Id"] == IMAGE, "image")
        result = limited(docker, row["contract"], IMAGE, BASE + "python3 -IB spice.py", payload)
    return json.loads(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("out", type=Path)
    opts = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    core._fresh(opts.out, (opts.project, root / "docs", root / "src", root / "ci"))
    net = ingest.extract(root / "docs/evaluation", opts.project)
    payload = canonical(dict(network=net, results=guest(net)))
    with opts.out.open("xb") as f:
        f.write(gzip.compress(payload, mtime=0))
    print(digest(payload))
