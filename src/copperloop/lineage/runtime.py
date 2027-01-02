"""Build a local participant filesystem from an explicit offline allowlist."""

import subprocess
import tarfile
from pathlib import PurePosixPath
from tempfile import TemporaryFile

from ..blind.workorder import digest, parse
from ..filterbench.worker import resolve
from ..transferlab.contract import need

PYTHON = "/opt/python/bin/python3.12"
ORIGIN = "sha256:4ab3d20a3cb9419ca7fcb370c249a06e6d44b4be5b9917350df11aee4788634c"
BUILD = """
set -eu
export LC_ALL=C
cd /tmp
mkdir -p lib64 lib/x86_64-linux-gnu opt/python/bin opt/python/lib opt/deps
cp -L /lib64/ld-linux-x86-64.so.2 lib64/
for f in libc.so.6 libpthread.so.0 libdl.so.2 libutil.so.1 librt.so.1 libm.so.6 libgcc_s.so.1 libstdc++.so.6; do
    cp -L /lib/x86_64-linux-gnu/$f lib/x86_64-linux-gnu/
done
p=/opt/uv/python/cpython-3.12.13-linux-x86_64-gnu
cp -L "$p/bin/python3.12" opt/python/bin/
cp -RL "$p/lib/python3.12" opt/python/lib/
for name in numpy numpy.libs shapely shapely.libs; do
    cp -RL "/opt/venv/lib/python3.12/site-packages/$name" opt/deps/
done
tar --format=gnu --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner \
 --exclude='__pycache__' --exclude='*.pyc' --exclude='site-packages' --exclude=tests \
 -cf - lib64 lib opt
"""
PROBE = """
import sys,json,os,importlib.util
sys.path.insert(0,"/opt/deps")
import numpy,shapely
print(json.dumps(dict(python=sys.version.split()[0],numpy=numpy.__version__,shapely=shapely.__version__,
    project=importlib.util.find_spec("copperloop") is not None,app=os.path.exists("/app"),uid=os.getuid())))
"""
EXPECTED = dict(
    python="3.12.13", numpy="2.5.5", shapely="2.2.0", project=False, app=False, uid=65532
)
FLAGS = [
    "--platform",
    "linux/amd64",
    "--pull=never",
    "--network",
    "none",
    "--user",
    "65532:65532",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges:true",
    "--read-only",
    "--pids-limit",
    "32",
    "--memory",
    "768m",
    "--cpus",
    "1",
    "--tmpfs",
    "/tmp:rw,nosuid,nodev,noexec,size=320m,mode=1777",
    "-e",
    "HOME=/tmp",
    "-e",
    "OPENBLAS_NUM_THREADS=1",
    "-w",
    "/tmp",
]


def validate(stream):
    seen = set()
    with tarfile.open(fileobj=stream, mode="r:") as tar:
        for member in tar:
            path = PurePosixPath(member.name)
            need(
                path.parts
                and not path.is_absolute()
                and ".." not in path.parts
                and path.parts[0] in ("opt", "lib", "lib64")
                and (member.isdir() or member.isfile())
                and member.name not in seen
                and "copperloop" not in member.name.lower()
                and not {"site-packages", "__pycache__"}.intersection(path.parts)
                and not member.name.endswith((".pth", ".pyc")),
                "unexpected_runtime_file",
            )
            seen.add(member.name)
    need(
        PYTHON[1:] in seen and {"opt/deps/numpy", "opt/deps/shapely"} <= seen, "runtime_incomplete"
    )
    stream.seek(0)
    raw = stream.read(256 * 1024 * 1024 + 1)
    need(len(raw) <= 256 * 1024 * 1024, "runtime_size")
    stream.seek(0)
    return dict(files=len(seen), archive=digest(raw), size=len(raw))


LAYER = "ff04ae243fa1bd1937975cfacb4067606542aa1df32e49752fad2d3586872c4e"


def inspect(image):
    actual = resolve(image)
    metadata = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            actual,
            "--format",
            "[{{json .Config}},{{json .RootFS.Layers}}]",
        ],
        capture_output=True,
        check=True,
        timeout=10,
    )
    need(parse(metadata.stdout) == [{}, ["sha256:" + LAYER]], "unexpected_layer")
    args = ["docker", "run", "--rm", *FLAGS, "--entrypoint", PYTHON, actual, "-ISB", "-c", PROBE]
    r = subprocess.run(args, check=True, capture_output=True, timeout=45)
    attributes = parse(r.stdout)
    need(attributes == EXPECTED, "unexpected_participant_runtime")
    return actual


def build(image):
    source = resolve(image)
    need(source == ORIGIN, "wrong_source_image")
    args = ["docker", "run", "--rm", *FLAGS, "--entrypoint", "sh", source, "-c", BUILD]
    with TemporaryFile() as stream:
        subprocess.run(args, check=True, stdout=stream, timeout=120)
        stream.seek(0)
        identity = validate(stream)
        need(identity["archive"] == LAYER, "runtime_archive_drift")
        raw = subprocess.run(
            ["docker", "import", "--platform", "linux/amd64", "-"],
            stdin=stream,
            capture_output=True,
            timeout=120,
            check=True,
        )
        target = inspect(raw.stdout.decode().strip())
    return dict(identity, source=source, image=target, attributes=EXPECTED)
