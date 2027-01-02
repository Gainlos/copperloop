"""Synthetic host-only boundary tests. No local image or external inputs required."""

import hashlib
import io
import json
import tarfile
from types import SimpleNamespace

import pytest

from copperloop.portability import handoff

IMAGE = "sha256:" + "a" * 64
TASK = "unit-fixture-v1"
SUB = "/app/submission"
OUT = "/app/output"


def payload(image=IMAGE, task=TASK, target=SUB):
    msg = f"copperloop-marker-v1\n{image}\n{task}\n{target}".encode()
    return hashlib.sha256(msg).hexdigest().encode() + b"\n"


def archive(marker, path="marker.txt", kind=tarfile.REGTYPE, mode=0o644, extra=None):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:", format=tarfile.USTAR_FORMAT) as tar:
        entry = tarfile.TarInfo(path)
        entry.mode = mode
        entry.type = kind
        if kind == tarfile.REGTYPE:
            entry.size = len(marker)
            tar.addfile(entry, io.BytesIO(marker))
        else:
            if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                entry.linkname = "../other"
            tar.addfile(entry)
        if extra is not None:
            tar.addfile(tarfile.TarInfo(extra), io.BytesIO())
    return buffer.getvalue()


def receipt(target=SUB):
    marker = payload(target=target)
    return dict(
        before=0,
        after=1,
        other=0,
        uid=65532,
        version=1,
        marker_bytes=65,
        archive_bytes=10240,
        marker_sha256=hashlib.sha256(marker).hexdigest(),
        archive_sha256=hashlib.sha256(archive(marker)).hexdigest(),
    )


def encoded(target=SUB):
    return (json.dumps(receipt(target), sort_keys=True, separators=(",", ":")) + "\n").encode()


@pytest.mark.parametrize("target", [SUB, OUT])
def test_expected_bytes_and_offline_receipt(monkeypatch, target):
    def forbidden(*args, **kwargs):
        pytest.fail("offline verification must never execute containers")

    monkeypatch.setattr(handoff.runtime, "inspect", forbidden)
    monkeypatch.setattr(handoff.subprocess, "run", forbidden)
    raw = archive(payload(target=target))
    assert handoff.validate(IMAGE, TASK, target, raw) is raw
    assert handoff.verify(IMAGE, TASK, target, json.loads(encoded(target))) is True
    assert "/" not in encoded(target).decode()


@pytest.mark.parametrize(
    "case",
    [
        "absolute",
        "traversal",
        "relative",
        "nested",
        "wrong",
        "link",
        "hardlink",
        "directory",
        "device",
        "sparse",
        "duplicate",
        "additional",
        "encoded_mode",
        "payload",
        "trailer",
        "truncated",
        "oversized",
        "empty",
        "mutable",
    ],
)
def test_producer_boundary(case):
    marker = payload()
    valid = archive(marker)
    variants = {
        "absolute": archive(marker, path="/app/submission/marker.txt"),
        "traversal": archive(marker, path="../marker.txt"),
        "relative": archive(marker, path="./marker.txt"),
        "nested": archive(marker, path="sub/marker.txt"),
        "wrong": archive(marker, path="wrong.txt"),
        "link": archive(marker, kind=tarfile.SYMTYPE),
        "hardlink": archive(marker, kind=tarfile.LNKTYPE),
        "directory": archive(marker, kind=tarfile.DIRTYPE),
        "device": archive(marker, kind=tarfile.CHRTYPE),
        "sparse": archive(marker, kind=tarfile.GNUTYPE_SPARSE),
        "duplicate": archive(marker, extra="marker.txt"),
        "additional": archive(marker, extra="second.txt"),
        "encoded_mode": archive(marker, mode=0o755),
        "payload": archive(b"z" * len(marker)),
        "trailer": valid[:-1] + b"x",
        "truncated": valid[:-1],
        "oversized": valid + b"\0",
        "empty": b"",
        "mutable": bytearray(valid),
    }
    with pytest.raises(ValueError, match="unexpected_marker_archive"):
        handoff.validate(IMAGE, TASK, SUB, variants[case])


@pytest.mark.parametrize(
    "binding",
    [
        ("sha256:" + "b" * 64, TASK, SUB),
        (IMAGE, "unit-fixture-v2", SUB),
        (IMAGE, TASK, OUT),
    ],
)
def test_no_cross_binding_replay(binding):
    with pytest.raises(ValueError):
        handoff.validate(*binding, archive(payload()))
    with pytest.raises(ValueError):
        handoff.verify(*binding, receipt())


@pytest.mark.parametrize(
    "mutation",
    [
        {"before": False},
        {"after": True},
        {"version": 1.0},
        {"uid": 0},
        {"other": 1},
        {"after": 2},
        {"archive_bytes": 10239},
        {"archive_sha256": "0" * 64},
        {"marker_sha256": "0" * 64},
        {"extra": "metadata"},
    ],
)
def test_receipt_is_exact(mutation):
    with pytest.raises(ValueError, match="unexpected_handoff_receipt"):
        handoff.verify(IMAGE, TASK, SUB, receipt() | mutation)


def test_missing_or_invalid_receipt():
    missing = receipt()
    del missing["before"]
    for invalid in (None, [], {}, missing):
        with pytest.raises(ValueError, match="unexpected_handoff_receipt"):
            handoff.verify(IMAGE, TASK, SUB, invalid)


@pytest.mark.parametrize(
    "args",
    [
        ("unbound-tag", TASK, SUB),
        ("sha256:" + "a" * 63, TASK, SUB),
        (IMAGE, "", SUB),
        (IMAGE, "../bad", SUB),
        (IMAGE, "bad\nvalue", SUB),
        (IMAGE, "x" * 97, SUB),
        (IMAGE, False, SUB),
        (IMAGE, TASK, OUT + "/"),
        (IMAGE, TASK, "/app"),
        (IMAGE, TASK, "/app/../tmp"),
        (IMAGE, TASK, "/app/output:rw"),
        (IMAGE, TASK, []),
    ],
)
def test_preflight_rejects_before_inspection(monkeypatch, args):
    monkeypatch.setattr(handoff.runtime, "inspect", lambda image: pytest.fail("bad arguments"))
    with pytest.raises(ValueError):
        handoff.conduct(*args)


@pytest.mark.parametrize("target", [SUB, OUT])
def test_two_separate_calls_pass_actual_producer_bytes_only(monkeypatch, target):
    operations = []
    raw = archive(payload(target=target))

    def inspect(image):
        operations.append("inspected")
        return image

    def run(command, *, input, capture_output, timeout):
        assert operations[0] == "inspected"
        assert command[:4] == ["docker", "run", "--rm", "-i"]
        flags = handoff.runtime.FLAGS
        assert command[4 : 4 + len(flags)] == flags
        assert "--read-only" in command and command[command.index("--network") + 1] == "none"
        assert command[command.index("--user") + 1] == "65532:65532"
        assert not {"--mount", "-v", "--volume", "--privileged"} & set(command)
        assert f"{target}:rw,nosuid,nodev,noexec,size=1m,uid=65532,gid=65532,mode=0700" in command
        assert command[-3:] == [IMAGE, TASK, target]
        assert command[-9:-4] == [handoff.runtime.PYTHON, IMAGE, "-I", "-B", "-c"]
        assert capture_output and 0 < timeout <= 60
        operations.append(command[-4])
        if len(operations) == 2:
            assert input == b""
            return SimpleNamespace(stdout=raw, returncode=0)
        assert input is raw
        return SimpleNamespace(stdout=encoded(target), returncode=0)

    monkeypatch.setattr(handoff.runtime, "inspect", inspect)
    monkeypatch.setattr(handoff.subprocess, "run", run)
    assert handoff.conduct(IMAGE, TASK, target) == receipt(target)
    assert operations == ["inspected", handoff._PRODUCE, handoff._CONSUME]


def test_runtime_mismatch_stops_before_producer(monkeypatch):
    monkeypatch.setattr(handoff.runtime, "inspect", lambda image: "sha256:" + "b" * 64)
    monkeypatch.setattr(handoff, "_run", lambda *args: pytest.fail("unverified image"))
    with pytest.raises(ValueError, match="unexpected_runtime"):
        handoff.conduct(IMAGE, TASK, SUB)


def test_no_consumer_when_output_unexpected(monkeypatch):
    monkeypatch.setattr(handoff.runtime, "inspect", lambda image: image)

    def run(image, task, target, raw=None):
        assert raw is None
        return archive(payload(), kind=tarfile.SYMTYPE)

    monkeypatch.setattr(handoff, "_run", run)
    with pytest.raises(ValueError):
        handoff.conduct(IMAGE, TASK, SUB)


@pytest.mark.parametrize(
    "bad",
    [
        b'{"uid":65532,' + encoded()[1:],
        encoded() + b"\n",
        encoded(OUT),
        b" " * 513,
        b"{}",
    ],
)
def test_malformed_consumer_rejected(monkeypatch, bad):
    monkeypatch.setattr(handoff.runtime, "inspect", lambda image: image)
    monkeypatch.setattr(
        handoff, "_run", lambda *args: archive(payload()) if len(args) == 3 else bad
    )
    with pytest.raises(ValueError):
        handoff.conduct(IMAGE, TASK, SUB)
