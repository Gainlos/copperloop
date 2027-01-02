"""Self-authored DW-HUB-200 design. Never loads an examiner or reference submission."""

import json
from pathlib import Path

import sexpdata

from ci import pcba_hub as hub
from ci import pcba_public_controls as public
from ci.pcba_dock import BASE, ORIGIN, limited
from copperloop.blind.workorder import digest
from copperloop.hubeco import layout, produce
from copperloop.transferlab.contract import need

SRC = Path(layout.__file__).parent
LIB = "ceaa3bb54b53f159359e33d1d65bb3918614289b2c78e8f46b6e9e1f96673e3c"
GUEST = BASE + "python3 -IB produce.py\n"
CODE = ("layout.py", "traces.py", "produce.py")
FW = ("hub.c", "hub.h")


def program(visible):
    code = {k: (SRC / k).read_bytes() for k in CODE}
    code.update({k: (hub.SRC / k).read_bytes() for k in FW})
    code["sexpdata.py"] = Path(sexpdata.__file__).read_bytes()
    need(digest(code["sexpdata.py"]) == LIB, "parser")
    code["instruction.md"] = visible["instruction.md"]
    code["inputs.json"] = json.dumps(
        {k: digest(v) for k, v in visible.items()}, sort_keys=True
    ).encode()
    return code


def bundle(files):
    return public.bundle({k: (v, 0o644) for k, v in files.items()})


def receive(raw):
    files = public.submission(raw)
    result = {k.removeprefix("app/submission/"): v[0] for k, v in files.items()}
    need(
        set(result) == set(layout.FILES) and bundle(dict(sorted(result.items()))) == raw,
        "noncanonical submission",
    )
    return result


def generate(docker, pilot, visible):
    need(docker.image(hub.IMAGE)["Id"] == hub.IMAGE, "toolchain")
    payload = program(visible)
    raw = limited(docker, pilot, hub.IMAGE, GUEST, bundle(payload))
    result = receive(raw)
    expected = produce.firmware(payload)
    need(all(result[k] == expected[k] for k in FW), "unexpected firmware")
    return result


def native(docker, pilot, files, *, base=False):
    payload = bundle({**files, "native.py": (SRC / "native.py").read_bytes()})
    cmd = BASE + "python3 -IB native.py " + ("hub" if base else "board")
    return [
        json.loads(limited(docker, pilot, image, cmd, payload)) for image in (hub.IMAGE, ORIGIN)
    ]


def controller(docker, pilot, files):
    expected = produce.firmware({k: (hub.SRC / k).read_bytes() for k in FW})
    need(all(files[k] == expected[k] for k in FW), "controller inputs")
    payload = bundle(
        {
            **expected,
            "mapping.py": (SRC / "mapping.py").read_bytes(),
            **{k: (hub.SRC / k).read_bytes() for k in ("exercise.py", "vectors.py")},
        }
    )
    return json.loads(limited(docker, pilot, hub.IMAGE, BASE + "python3 -IB mapping.py", payload))


def pilot(out):
    import tempfile

    from copperloop.hub import runner
    from copperloop.hubeco import verify
    from copperloop.revision import core

    root = Path(__file__).resolve().parents[1]
    prior = runner.load(root / "docs/evaluation/v80")["current"]["batch"]
    row, visible = hub.context()
    need({k: digest(v) for k, v in visible.items()} == prior["input"], "inputs")
    core._fresh(out, (root / "docs", root / "src", root / "ci"))
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        need(docker.image(ORIGIN)["Id"] == ORIGIN, "cross-check image")
        contract = row["contract"]
        project = generate(docker, contract, visible)
        core._write_snapshot(out / "project", project)
        snapshot = core._read_snapshot(out / "project", core._index(project))
        inspected = verify.inspect(snapshot, visible)
        base = {k[9:]: v for k, v in visible.items() if k.startswith("baseline/")}
        observed = dict(
            summary=inspected,
            base=native(docker, contract, base, base=True),
            submitted=native(docker, contract, snapshot),
            controller=controller(docker, contract, snapshot),
        )
    core._write_record(out / "record.json", observed)
    return verify.reconcile(
        inspected,
        observed["base"],
        observed["submitted"],
        observed["controller"],
        prior["report"]["results"]["original"],
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    print(json.dumps(pilot(parser.parse_args().out), sort_keys=True))
