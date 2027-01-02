"""Reproduce one development submission, keeping the public examiner separate."""

import argparse
import io
import json
import subprocess
import tarfile
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from ci import pcba_public as source
from ci import pcba_public_controls as public
from copperloop.docking import candidate, contract, delivery
from copperloop.lineage.runtime import ORIGIN
from copperloop.revision import core

TASK = candidate.TASK
ROOT = Path(__file__).resolve().parents[1]
SRC = Path(delivery.__file__).parent
IMAGE = "sha256:f14e4e604bd6ddad938c4928e0dcbf797671c5c8b42398ec05b08ad5b25a51cc"
CONTEXT = "4665abfdb7aa6ba30d33b5c859c11629a45284102c9a277fe5be0e343e306030"
BASE = """
set -eu
export HOME=/tmp XDG_CONFIG_HOME=/tmp/config XDG_CACHE_HOME=/tmp/cache LC_ALL=C.UTF-8
cd /tmp
tar --no-same-owner -xf -
"""
PRODUCE = (
    BASE
    + """
python3 -IB delivery.py check
mkdir -p /app/output/dock
python3 -B design.py >/tmp/design.log 2>&1
python3 -IB delivery.py send
"""
)
NATIVE = (
    BASE
    + """
cd app/output/dock
version="$(kicad-cli version)"
libdir=/tmp/config/kicad/${version%.*}
mkdir -p "$libdir"
cp /usr/share/kicad/template/fp-lib-table "$libdir/"
if [ "$version" = "9.0.8" ];then
 python3 -IB - <<'FILL'
import pcbnew as k
p='dock.kicad_pcb'
pcb=k.LoadBoard(p)
for zone in pcb.Zones():
    zone.UnFill()
k.ZONE_FILLER(pcb).Fill(pcb.Zones())
k.SaveBoard(p,pcb)
FILL
 kicad-cli pcb drc --schematic-parity --format json -o /tmp/d.json dock.kicad_pcb >/dev/null
elif [ "$version" = "10.0.8" ];then
 kicad-cli pcb drc --refill-zones --save-board --schematic-parity --format json -o /tmp/d.json dock.kicad_pcb >/dev/null
else exit 2;fi
kicad-cli sch erc --format json -o /tmp/e.json dock.kicad_sch >/dev/null
python3 -IB - "$version" <<'COUNT'
import json,sys,collections
from pathlib import Path
d=json.loads(Path("/tmp/d.json").read_text())
e=json.loads(Path("/tmp/e.json").read_text())
def stats(values):
    return {s:dict(collections.Counter(v["type"] for v in values if v["severity"]==s)) for s in ("error","warning")}
print(json.dumps(dict(version=sys.argv[1],refilled=True,drc=stats(d["violations"]),
 unconnected=len(d["unconnected_items"]),parity=len(d["schematic_parity"]),
 erc=stats([v for sheet in e["sheets"] for v in sheet["violations"]]))))
COUNT
"""
)


def context():
    (row,) = [r for r in source.inventory()["archives"] if r["file"] == "tasks/" + TASK + ".zip"]
    meta = json.loads(source.snapshot_file("meta.json", "", 65536, False))
    source.require(
        meta["cardData"]["license"] == "cc-by-4.0" and meta["gated"] is False, "dataset terms"
    )
    with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
        env = public.stage(z, TASK, "environment")
        build = public.bundle(env)
        source.require(source.digest(build) == CONTEXT, "inconsistent context")
        brief = z.read(TASK + "/instruction.md")
    visible = {"/tmp/instruction.md": source.digest(brief)}
    visible.update(
        {"/app/" + k: source.digest(v[0]) for k, v in env.items() if k.startswith("given/")}
    )
    source.require(len(visible) == 15 and len(env) == 15, "visible files")
    return row, build, visible, brief


def load(docker, pilot, build):
    try:
        record = docker.image(IMAGE)
    except RuntimeError:
        image = docker.build(pilot, build)
        source.require(image == IMAGE, "unrecognized Docker output")
        record = docker.image(image)
    source.require(record["Id"] == IMAGE, "image pin")
    source.require(docker.image(ORIGIN)["Id"] == ORIGIN, "physical worker")


def limited(docker, pilot, image, script, data):
    name = "dock-guest-" + uuid.uuid4().hex
    flags = public.run_flags("probe", pilot)
    flags[flags.index("--workdir=/app")] = "--workdir=/tmp"
    if script == PRODUCE:
        flags += [
            "--tmpfs",
            "/app/output:rw,nosuid,nodev,noexec,size=64m,uid=65532,gid=65532,mode=0755",
        ]
    try:
        return docker.invoke(
            "run", "-i", "--name", name, *flags, image, "-c", script, data=data, timeout=120
        )
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        docker.invoke("rm", "-f", name, timeout=20)
        raise


def payload(brief, visible):
    code = {f: ((SRC / f).read_bytes(), 0o644) for f in delivery.CODE}
    return public.bundle(
        {
            **code,
            "instruction.md": (brief, 0o644),
            "visible.json": (json.dumps(visible, sort_keys=True).encode(), 0o644),
        }
    )


def generate(docker, pilot, brief, visible):
    raw = limited(docker, pilot, IMAGE, PRODUCE, payload(brief, visible))
    return candidate.receive(raw, expected=delivery.NAMES)


def files(packed, binding):
    return candidate.verified_files(packed, binding, expected=delivery.NAMES)


def materialize(packed, binding):
    return {Path(name).name: data for name, (data, _) in files(packed, binding).items()}


def checks(docker, pilot, packed, binding):
    files(packed, binding)
    return [json.loads(limited(docker, pilot, image, NATIVE, packed)) for image in (IMAGE, ORIGIN)]


def build_board(out):
    row, build, visible, brief = context()
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        load(docker, row["contract"], build)
        packed, receipt = generate(docker, row["contract"], brief, visible)
        binding = receipt["binding_sha256"]
        core._write_snapshot(out, materialize(packed, binding))
        return dict(receipt=receipt, checks=checks(docker, row["contract"], packed, binding))


def spec(folder, receipt, observed):
    row, _, visible, _ = context()
    return contract.seal(
        folder, ROOT, visible, row, receipt, observed, CONTEXT, IMAGE, ORIGIN, source.REVISION
    )


def attempt(docker, inputs, arm, policy, sink):
    row, _, visible, brief = inputs
    pilot = row["contract"]
    started = time.monotonic()
    result = dict(arm=arm, reward=None)
    phase = "producer"
    try:
        if arm == "independent":
            raw = limited(docker, pilot, IMAGE, PRODUCE, payload(brief, visible))
            phase = "handoff"
            packed, receipt = candidate.receive(raw, expected=delivery.NAMES)
            source.require(contract.pin(receipt) == contract.pin(policy["receipt"]), "design drift")
            binding = receipt["binding_sha256"]
            delivered = files(packed, binding)
            board = materialize(packed, binding)
            core._write_snapshot(sink / "dock", board)
            result["binding"] = binding
            phase = "preflight"
            result["checks"] = checks(docker, pilot, packed, binding)
            source.require(
                contract.pin(policy["checks"]) == contract.pin(result["checks"]), "preflight drift"
            )
        elif arm == "reference":
            with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
                package = public.bundle(public.stage(z, TASK, "solution"))
            raw = docker.run(IMAGE, pilot, "solution", package)
            phase = "handoff"
            delivered = public.submission(raw, pilot["artifacts"][0])
        else:
            source.require(arm == "noop", "unknown arm")
            delivered = {}
        phase = "verifier"
        with zipfile.ZipFile(io.BytesIO(source.task_bytes(row))) as z:
            tests = public.stage(z, TASK, "tests")
        source.require(not (tests.keys() & delivered.keys()), "input collision")
        raw = docker.run(IMAGE, pilot, "tests", public.bundle({**tests, **delivered}))
        phase = "reward"
        verdict = contract.reward(raw, public.ERRORS)
        source.require(
            verdict["reward"] == public.parse_reward(raw.splitlines()[-1]), "readback mismatch"
        )
        result.update(status="scored", **verdict)
    except subprocess.TimeoutExpired:
        result.update(status="timeout", phase=phase)
    except (
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        OSError,
        tarfile.TarError,
        zipfile.BadZipFile,
    ):
        result.update(status="unscored", phase=phase)
    result["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    core._write_record(sink / (arm + ".json"), result)
    print(json.dumps({k: v for k, v in result.items() if k != "checks"}), flush=True)
    return result


def trial(folder, sink):
    from copperloop.docking.archive import POLICY

    policy = contract.read(folder, POLICY)
    source.require(
        contract.pin(spec(folder, policy["receipt"], policy["checks"])) == POLICY, "execution drift"
    )
    inputs = context()
    row, build, *_ = inputs
    core._fresh(sink, (folder, source.CACHE, ROOT / "src"))
    with tempfile.TemporaryDirectory() as t:
        docker = public.Docker(Path(t))
        load(docker, row["contract"], build)
        tools = docker.run(IMAGE, row["contract"], "probe").decode().splitlines()
        source.require(
            tools == ["9.0.8", "ngspice-44.2", "absent", "Python 3.13.5", "-1 38 65532"],
            "runtime drift",
        )
        sink.mkdir(parents=True)
        core._write_record(sink / "started.json", dict(policy=POLICY, tools=tools))
        rows = [attempt(docker, inputs, a, policy, sink) for a in contract.ARMS]
        record = dict(policy=POLICY, tools=tools, runs=rows)
        core._write_record(sink / "batch.json", record)
        return 0 if all(r["status"] == "scored" for r in rows) else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("trial", "export"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    folder = ROOT / "docs/evaluation/v72"
    source.require(".." not in args.out.parts, "out path")
    if args.action == "trial":
        return trial(folder, args.out)
    from copperloop.docking.archive import POLICY

    contract.read(folder, POLICY)
    core._fresh(args.out, (folder, source.CACHE, ROOT / "src"))
    entry = build_board(args.out)
    source.require(
        contract.pin(spec(folder, entry["receipt"], entry["checks"])) == POLICY,
        "independent reproduction differs",
    )
    print(json.dumps(entry))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
