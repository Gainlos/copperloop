"""Two-process, synthetic marker handoff in a checked local runtime.

One fixed USTAR encoding is admissible. No upstream files, executable submissions,
shared volumes, general-purpose tar extraction or grading code are involved.
"""

import hashlib
import io
import json
import re
import subprocess
import tarfile

from copperloop.lineage import runtime

_TARGETS = ("/app/submission", "/app/output")
_DOMAIN = "copperloop-marker-v1"


def _marker(image: str, task: str, target: str) -> bytes:
    if type(image) is not str or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("image_id")
    if type(task) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", task):
        raise ValueError("task_id")
    if type(target) is not str or target not in _TARGETS:
        raise ValueError("target")
    context = "\n".join((_DOMAIN, image, task, target)).encode("ascii")
    return hashlib.sha256(context).hexdigest().encode("ascii") + b"\n"


def _archive(payload: bytes) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as handle:
        entry = tarfile.TarInfo("marker.txt")
        entry.size, entry.mode = len(payload), 0o644
        handle.addfile(entry, io.BytesIO(payload))
    return stream.getvalue()


def validate(image: str, task: str, target: str, raw: bytes) -> bytes:
    """Reject any deviation before parsing any producer-controlled headers."""
    expected = _archive(_marker(image, task, target))
    if type(raw) is not bytes or len(raw) != len(expected) or raw != expected:
        raise ValueError("unexpected_marker_archive")
    return raw


def verify(image: str, task: str, target: str, record: dict) -> bool:
    """Check a complete receipt offline. A receipt alone is not execution attestation."""
    marker = _marker(image, task, target)
    raw = _archive(marker)
    expected = dict(
        version=1,
        uid=65532,
        before=0,
        after=1,
        other=0,
        marker_bytes=len(marker),
        marker_sha256=hashlib.sha256(marker).hexdigest(),
        archive_bytes=len(raw),
        archive_sha256=hashlib.sha256(raw).hexdigest(),
    )
    if (
        type(record) is not dict
        or record.keys() != expected.keys()
        or any(type(record[k]) is not type(v) or record[k] != v for k, v in expected.items())
    ):
        raise ValueError("unexpected_handoff_receipt")
    return True


# These are fixed programs. Inputs are never interpolated into code or a shell command.
_COMMON = r"""
import hashlib, io, json, os, signal, stat, sys, tarfile
from pathlib import Path

signal.alarm(15)
image,task,target=sys.argv[1:]
location=Path(target)
other=Path("/app/output" if target=="/app/submission" else "/app/submission")
context="\n".join(("copperloop-marker-v1",image,task,target)).encode("ascii")
expected=hashlib.sha256(context).hexdigest().encode("ascii")+b"\n"

def require(ok):
    if not ok:
        raise SystemExit(42)

uid=os.getuid()
require(uid==os.geteuid()==os.getgid()==os.getegid()==65532)
require(os.statvfs("/").f_flag & os.ST_RDONLY)
require(location.is_mount() and not location.is_symlink())
flags=os.statvfs(location).f_flag
require(not flags & os.ST_RDONLY and flags & os.ST_NOEXEC and flags & os.ST_NOSUID and flags & os.ST_NODEV)

def inspect_location():
    require(not os.path.lexists(other))
    require(list(location.parent.iterdir()) == [location])
    return sorted(p.name for p in location.iterdir())

before=inspect_location()
require(before==[])

def save(payload):
    require(payload==expected)
    path=location/"marker.txt"
    with path.open("xb") as stream:
        stream.write(payload)
    status=path.lstat()
    require(stat.S_ISREG(status.st_mode) and status.st_nlink==1 and status.st_uid==uid)
    result=path.read_bytes()
    require(inspect_location()==["marker.txt"] and result==expected)
    return result
"""

_PRODUCE = (
    _COMMON
    + r"""
marker=save(expected)
stream=io.BytesIO()
with tarfile.open(fileobj=stream,mode="w:",format=tarfile.USTAR_FORMAT) as tar:
    entry=tarfile.TarInfo("marker.txt")
    entry.mode=0o644
    entry.size=len(marker)
    tar.addfile(entry,io.BytesIO(marker))
sys.stdout.buffer.write(stream.getvalue())
"""
)

_CONSUME = (
    _COMMON
    + r"""
# The host already compared the complete uncompressed archive with the sole allowed encoding.
raw=sys.stdin.buffer.read(10241)
require(len(raw)==10240)
with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as tar:
    one,=tar.getmembers()
    require(one.name=="marker.txt" and one.type==tarfile.REGTYPE and one.size==len(expected))
    marker=save(tar.extractfile(one).read())
receipt=dict(
    version=1,uid=uid,before=len(before),after=len(inspect_location()),
    other=int(os.path.lexists(other)),marker_bytes=len(marker),
    marker_sha256=hashlib.sha256(marker).hexdigest(),
    archive_bytes=len(raw),archive_sha256=hashlib.sha256(raw).hexdigest())
print(json.dumps(receipt,sort_keys=True,separators=(",",":")))
"""
)


def _run(image: str, task: str, target: str, raw: bytes | None = None) -> bytes:
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        *runtime.FLAGS,
        "--log-driver=none",
        "--ulimit",
        "core=0:0",
        "--tmpfs",
        f"{target}:rw,nosuid,nodev,noexec,size=1m,uid=65532,gid=65532,mode=0700",
        "--entrypoint",
        runtime.PYTHON,
        image,
        "-I",
        "-B",
        "-c",
        _PRODUCE if raw is None else _CONSUME,
        image,
        task,
        target,
    ]
    result = subprocess.run(
        command, input=b"" if raw is None else raw, capture_output=True, timeout=45
    )
    if result.returncode:
        raise RuntimeError("marker_producer" if raw is None else "marker_consumer")
    return result.stdout


def conduct(image: str, task: str, target: str) -> dict:
    """Inspect before execution. Only the exact marker archive crosses the process boundary."""
    _marker(image, task, target)
    if runtime.inspect(image) != image:
        raise ValueError("unexpected_runtime")
    raw = validate(image, task, target, _run(image, task, target))
    result = _run(image, task, target, raw)
    if len(result) > 512:
        raise ValueError("oversize_receipt")
    record = json.loads(result)
    verify(image, task, target, record)
    if result != (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii"):
        raise ValueError("unexpected_receipt_encoding")
    return record
