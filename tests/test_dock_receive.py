"""In-memory synthetic tests, no upstream data or container required."""

import hashlib
import io
import json
import tarfile
import unittest
from unittest.mock import patch

from copperloop.docking import candidate

SAMPLE = [
    ("board.kicad_pcb", b"(kicad_pcb (version 20241229))\n"),
    ("board.kicad_sch", b"(kicad_sch (version 20241229))\n"),
    ("parts.csv", b"Ref,Part\r\nJ1,Header\r\n"),
    ("board.kicad_pro", b'{"board": {}}'),
    ("summary.json", b'{"design":"synthetic"}\n'),
]


def archive(rows, *, mode=0o644, kind=b"0", link="", owner=0, fmt=tarfile.USTAR_FORMAT):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:", format=fmt) as tar:
        for name, data in rows:
            entry = tarfile.TarInfo(name)
            entry.type = kind
            entry.linkname = link
            entry.mode = mode
            entry.uid = entry.gid = owner
            entry.mtime = owner * 7
            entry.uname = entry.gname = "guest" if owner else ""
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    return stream.getvalue()


def revised_header(raw, index, data):
    revised = bytearray(raw)
    revised[index : index + len(data)] = data
    revised[148:156] = b" " * 8
    revised[148:156] = f"{sum(revised[:512]):06o}\0 ".encode("ascii")
    return bytes(revised)


class HandoffTests(unittest.TestCase):
    def test_stable_byte_output_and_receipt(self):
        raw = archive(SAMPLE)
        packed, receipt = candidate.receive(raw)
        other = archive(reversed(SAMPLE), owner=65532, mode=0o600)
        self.assertNotEqual(other, raw)
        self.assertEqual(candidate.receive(io.BytesIO(other)), (packed, receipt))
        self.assertEqual(receipt["task"], "rf-dock-v0.1-design")
        self.assertEqual(receipt["target"], "/app/output/dock")
        self.assertEqual(receipt["file_count"], 5)
        self.assertEqual(receipt["payload_bytes"], sum(len(data) for _, data in SAMPLE))
        self.assertEqual(receipt["archive_bytes"], len(packed))
        self.assertEqual(receipt["archive_sha256"], hashlib.sha256(packed).hexdigest())
        expected_files = [
            dict(name=k, size=len(v), sha256=hashlib.sha256(v).hexdigest())
            for k, v in sorted(SAMPLE)
        ]
        self.assertEqual(receipt["files"], expected_files)
        binding = receipt.pop("binding_sha256")
        encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), binding)
        expected = {"app/output/dock/" + name: (data, 0o644) for name, data in sorted(SAMPLE)}
        self.assertEqual(candidate.verified_files(packed, binding), expected)
        with tarfile.open(fileobj=io.BytesIO(packed), mode="r:") as parsed:
            self.assertEqual(parsed.getnames(), list(expected))
            for member in parsed:
                self.assertTrue(member.isfile())
                self.assertEqual(member.mode, 0o644)
                self.assertEqual((member.uid, member.gid, member.mtime), (0, 0, 0))
                self.assertEqual(parsed.extractfile(member).read(), expected[member.name][0])

    def test_binding_detects_content_destination_and_noncanonical_metadata(self):
        packed, receipt = candidate.receive(archive(SAMPLE))
        pin = receipt["binding_sha256"]
        modified = packed.replace(b"synthetic", b"different")
        for raw, digest in (
            (modified, pin),
            (packed, "0" * 64),
            (revised_header(packed, 0, b"app/other/"), pin),
            (revised_header(packed, 100, b"0000600\0"), pin),
            (packed + bytes(512), pin),
        ):
            with self.assertRaises(ValueError):
                candidate.verified_files(raw, digest)
        for prefix in ("app/output/", "app/output/dock/dock/", "app/submission/dock/"):
            wrong = archive([(prefix + k, v) for k, v in sorted(SAMPLE)])
            with self.assertRaisesRegex(ValueError, "wrong handoff target|invalid name"):
                candidate.verified_files(wrong, pin)
        with self.assertRaises(ValueError):
            candidate.receive(packed)

    def test_configured_manifest(self):
        name = "board.kicad_sch"
        item = archive([SAMPLE[1]])
        packed, receipt = candidate.receive(item, allowed={".kicad_sch"}, expected=[name])
        pin = receipt["binding_sha256"]
        self.assertIn(
            "app/output/dock/" + name, candidate.verified_files(packed, pin, expected=[name])
        )
        with self.assertRaises(ValueError):
            candidate.verified_files(packed, pin, expected=["other.kicad_sch"])
        with self.assertRaises(ValueError):
            candidate.receive(archive(SAMPLE), expected=[name])
        for options in (
            {"allowed": [".json"]},
            {"allowed": [".py", ".kicad_sch"]},
            {"allowed": []},
            {"allowed": ".kicad_sch"},
            {"expected": [name, name]},
            {"expected": ["absent.json", name]},
            {"expected": ["/" + name]},
            {"expected": [1]},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                candidate.receive(item, **options)

    def test_reject_paths_names_and_duplicates(self):
        for name in (
            "/x.json",
            "../x.json",
            "./x.json",
            "more/x.json",
            "a//x.json",
            "tests/x.json",
            "dock/x.json",
            "app/output/dock/x.json",
            "a\\x.json",
            ".x.json",
            ".json",
            "-n.json",
            "a:b.json",
            "x.py",
            "x.sh",
            "x.sh.json",
            "x.json ",
            "x.JSON",
            "a b.json",
            "caf\u00e9.json",
            "x" * 65 + ".json",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                candidate.receive(archive([(name, b"{}")]))
        for second in ("x.json", "X.json"):
            with self.assertRaises(ValueError):
                candidate.receive(archive([("x.json", b"{}"), (second, b"{}")]))

    def test_reject_nonregular_extensions_and_execution(self):
        for kind in (b"1", b"2", b"3", b"4", b"5", b"6", b"7", b"L", b"K", b"S", b"x", b"g"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                candidate.receive(archive([("a.json", b"{}")], kind=kind))
        for mode in (0o755, 0o641, 0o4644, 0o2644, 0o1644):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                candidate.receive(archive(SAMPLE, mode=mode))
        with self.assertRaises(ValueError):
            candidate.receive(archive(SAMPLE, link="unused"))
        with self.assertRaises(ValueError):
            candidate.receive(archive(SAMPLE, fmt=tarfile.GNU_FORMAT))
        with self.assertRaises(ValueError):
            candidate.receive(archive([("x" * 102 + ".json", b"{}")], fmt=tarfile.PAX_FORMAT))

    def test_bad_tar_frames(self):
        raw = archive([("x.json", b"{}")])
        for malformed in (
            b"",
            bytes(10240),
            raw[:512],
            raw[:1024],
            raw[:1536],
            raw[:-1],
            raw + b"x",
            raw + raw,
            raw[:514] + b"x" + raw[515:],
            raw[:1024] + bytes(1024) + raw,
            b"!" + raw[1:],
            revised_header(raw, 8, b"hidden"),
            revised_header(raw, 345, b"elsewhere"),
            revised_header(raw, 124, b"77777777777\0"),
            revised_header(raw, 156, b"\0"),
        ):
            with self.assertRaises(ValueError):
                candidate.receive(malformed)
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            tar.addfile(tarfile.TarInfo("x.json"))
        with self.assertRaises(ValueError):
            candidate.receive(stream.getvalue())

    def test_text_and_file_framing(self):
        for name, data in (
            ("x.json", b""),
            ("x.json", b"{}\x00"),
            ("x.json", b"#!" + b"ignored"),
            ("x.json", b'{"x": 1, "x": 2}'),
            ("x.json", b"[NaN]"),
            ("x.json", b"\xff"),
            ("x.kicad_pro", b"[]"),
            ("x.kicad_sch", b"(kicad_pcb)"),
            ("x.kicad_pcb", b"print(1)"),
            ("x.csv", b"#!ignored\na,b"),
            ("x.csv", b"one"),
            ("x.csv", b"a,b\nc"),
            ("x.csv", b'a,b\n1,"broken'),
        ):
            with self.subTest(name=name, data=data), self.assertRaises(ValueError):
                candidate.receive(archive([(name, data)]))

    def test_bounded_reader_and_resource_limits(self):
        raw = archive(SAMPLE)

        class Fragmented(io.BytesIO):
            def read(self, n):
                return super().read(min(23, n))

        self.assertEqual(candidate.receive(Fragmented(raw)), candidate.receive(raw))
        with patch.object(candidate, "MAX_ARCHIVE", 1000):
            source = Fragmented(raw)
            with self.assertRaises(ValueError):
                candidate.receive(source)
            self.assertEqual(source.tell(), 1001)
            with self.assertRaises(ValueError):
                candidate.receive(raw)
        for bound, limit in (("MAX_FILES", 4), ("MAX_FILE", 5), ("MAX_TOTAL", 33)):
            with patch.object(candidate, bound, limit), self.assertRaises(ValueError):
                candidate.receive(raw)
        for invalid in (None, "", io.StringIO("bogus")):
            with self.assertRaises(ValueError):
                candidate.receive(invalid)


if __name__ == "__main__":
    unittest.main()
