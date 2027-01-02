"""Bounded, in-memory data handoff for the rf-dock final-stage experiment.

The producer must send an uncompressed USTAR made from explicit basenames.
No directory entries, './' prefixes or extended headers are accepted. Only
the host adds the mandatory app/output/dock/ prefix. It never extracts
paths or runs a submitted program. File framing checks
do not certify CAD semantics or make downstream parsers safe to run on host.
"""

import csv
import hashlib
import io
import json
import re
import tarfile

TASK = "rf-dock-v0.1-design"
TARGET = "/app/output/dock"
ALLOWED = frozenset(
    {".kicad_pcb", ".kicad_sch", ".kicad_pro", ".kicad_sym", "sym-lib-table", ".csv", ".json"}
)
MAX_ARCHIVE = 32 * 1024**2
MAX_TOTAL = 24 * 1024**2
MAX_FILE = 8 * 1024**2
MAX_FILES = 32
_BLOCK = 512
_PREFIX = TARGET.lstrip("/") + "/"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(source):
    if type(source) is bytes:
        _require(len(source) <= MAX_ARCHIVE, "archive limit")
        return source
    _require(callable(getattr(source, "read", None)), "binary stream required")
    buf = bytearray()
    while True:
        n = min(65536, MAX_ARCHIVE + 1 - len(buf))
        chunk = source.read(n)
        _require(type(chunk) is bytes and len(chunk) <= n, "invalid stream")
        if not chunk:
            return bytes(buf)
        buf.extend(chunk)
        _require(len(buf) <= MAX_ARCHIVE, "archive limit")


def _set(values):
    _require(type(values) in (list, tuple, set, frozenset), "invalid file policy")
    _require(all(type(v) is str for v in values), "invalid file policy")
    _require(0 < len(values) == len(set(values)), "duplicate or empty policy")
    return frozenset(values)


def _name(name, allowed):
    if name == "sym-lib-table" and name in allowed:
        return name
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.[a-z_]+", name), "invalid name")
    ext = name[name.index(".") :]
    _require(ext in allowed, "unsupported extension")
    return ext


def _octal(raw):
    _require(re.fullmatch(rb"[0-7]+[\0 ]+", raw), "invalid tar number")
    return int(raw.rstrip(b"\0 "), 8)


def _header(block, prefix):
    # Parse only a single, fixed-size header. Never let a general tar reader
    # interpret PAX, GNU long names, compressed streams or sparse extensions.
    _require(block[257:265] == tarfile.POSIX_MAGIC and block[156:157] == b"0", "not regular USTAR")
    _require(not any(block[157:257]) and not any(block[345:]), "link, prefix or extra header")
    _require(not block[329:345].strip(b"0\0 "), "device metadata")
    for field in (block[265:297], block[297:329]):
        _require(re.fullmatch(rb"[A-Za-z0-9._-]*\0*", field), "owner metadata")
    checksum = sum(block[:148]) + 8 * 32 + sum(block[156:])
    _require(_octal(block[148:156]) == checksum, "header checksum")
    mode = _octal(block[100:108])
    _require(mode & ~0o666 == 0, "executable or special permissions")
    for lo, hi in ((108, 116), (116, 124), (136, 148)):
        _octal(block[lo:hi])
    path, _, hidden = block[:100].partition(b"\0")
    _require(not any(hidden), "hidden filename bytes")
    name = path.decode("ascii")
    _require(name.startswith(prefix), "wrong handoff target")
    return name[len(prefix) :], _octal(block[124:136])


def _unique_json(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def _nonfinite(_):
    raise ValueError("nonfinite JSON")


def _data(ext, payload):
    text = payload.decode("utf-8")
    _require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text), "binary payload")
    text = text.strip()
    _require(text and not text.startswith(("#!", "\ufeff")), "script or empty payload")
    if ext == "sym-lib-table":
        from .diagram import TABLE

        _require(payload == TABLE.encode("ascii"), "invalid local library target")
    elif ext == ".kicad_sym":
        _require(text.startswith("(kicad_symbol_lib") and text.endswith(")"), "library root")
    elif ext in (".kicad_pcb", ".kicad_sch"):
        _require(
            re.match(r"\(" + ext[1:] + r"(?=\s|\))", text) and text.endswith(")"),
            "unexpected CAD root",
        )
    elif ext in (".json", ".kicad_pro"):
        _require(len(payload) <= 1024**2, "JSON limit")
        try:
            obj = json.loads(text, parse_constant=_nonfinite, object_pairs_hook=_unique_json)
        except (ValueError, RecursionError) as error:
            raise ValueError("invalid JSON") from error
        _require(type(obj) is dict or (ext == ".json" and type(obj) is list), "JSON structure")
    else:
        try:
            rows = csv.reader(io.StringIO(text, newline=""), strict=True)
            width = len(next(rows))
            _require(2 <= width <= 256, "CSV header")
            for i, row in enumerate(rows):
                _require(i < 65536 and len(row) == width, "CSV row")
        except (StopIteration, csv.Error) as error:
            raise ValueError("invalid CSV") from error


def _files(raw, prefix, allowed, expected):
    allowed = _set(allowed)
    _require(allowed <= ALLOWED, "unsupported file policy")
    if expected is not None:
        expected = _set(expected)
        for item in expected:
            _name(item, allowed)
    _require(len(raw) % _BLOCK == 0, "unaligned archive")
    pos = total = 0
    files = {}
    seen = set()
    while pos < len(raw):
        block = raw[pos : pos + _BLOCK]
        if not any(block):
            _require(len(raw) - pos >= 2 * _BLOCK and not any(raw[pos:]), "invalid trailer")
            _require(files and (expected is None or expected == files.keys()), "wrong file set")
            return files
        _require(len(files) < MAX_FILES, "member limit")
        name, size = _header(block, prefix)
        ext = _name(name, allowed)
        _require(name.lower() not in seen, "duplicate or colliding name")
        seen.add(name.lower())
        _require(expected is None or name in expected, "unlisted file")
        total += size
        _require(0 < size <= MAX_FILE and total <= MAX_TOTAL, "payload limit")
        start = pos + _BLOCK
        end = start + size
        pos = end + (-size % _BLOCK)
        _require(pos <= len(raw) and not any(raw[end:pos]), "truncated file or hidden padding")
        payload = raw[start:end]
        _data(ext, payload)
        files[name] = payload
    raise ValueError("missing tar trailer")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(files):
    stream = io.BytesIO()
    manifest = []
    with tarfile.open(fileobj=stream, mode="w:", format=tarfile.USTAR_FORMAT) as tar:
        for name in sorted(files):
            data = files[name]
            entry = tarfile.TarInfo(_PREFIX + name)
            entry.mode, entry.size = 0o644, len(data)
            entry.uid = entry.gid = entry.mtime = 0
            entry.uname = entry.gname = ""
            tar.addfile(entry, io.BytesIO(data))
            manifest.append(dict(name=name, size=len(data), sha256=_sha(data)))
    packed = stream.getvalue()
    _require(len(packed) <= MAX_ARCHIVE, "repacked archive limit")
    receipt = dict(
        schema="rf-dock-candidate-v1",
        task=TASK,
        target=TARGET,
        files=manifest,
        file_count=len(files),
        payload_bytes=sum(map(len, files.values())),
        archive_bytes=len(packed),
        archive_sha256=_sha(packed),
    )
    record = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode("ascii")
    receipt["binding_sha256"] = _sha(record)
    return packed, receipt


def receive(source, *, allowed=ALLOWED, expected=None):
    """Accept a binary stream or bytes. Return canonical USTAR bytes and JSON receipt.

    allowed can only narrow ALLOWED. Pass expected as a trusted, complete
    set of permitted and mandatory basenames once the task contract is known.
    """
    return _canonical(_files(_read(source), "", allowed, expected))


def verified_files(packed, binding_sha256, *, allowed=ALLOWED, expected=None):
    """Verify against a separately retained host binding before assembling grader input.

    The returned mapping has the shape expected by pcba_public_controls.bundle.
    An untrusted party supplying both an archive and its hash gives no provenance.
    """
    _require(type(packed) is bytes and type(binding_sha256) is str, "invalid handoff")
    files = _files(_read(packed), _PREFIX, allowed, expected)
    canonical, receipt = _canonical(files)
    _require(
        packed == canonical and receipt["binding_sha256"] == binding_sha256, "binding mismatch"
    )
    return {_PREFIX + name: (files[name], 0o644) for name in sorted(files)}
