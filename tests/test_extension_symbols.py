"""No local source cache is needed. Only the pre-committed metadata and an artificial library."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.board import child, children
from copperloop.extension import symbols


def test_expected_source_is_the_frozen_development_schematic():
    archive = Path(__file__).resolve().parents[1] / "docs/evaluation/v39"

    def row(name):
        data = json.loads((archive / name).read_text())
        (item,) = (entry for entry in data if entry["id"] == "SNS07")
        return item

    source = row("sources.json")
    assert source["split"] == "dev"
    (original,) = (
        item for item in row("source-lock.json")["files"] if item["path"] == source["schematic"]
    )
    assert original["sha256"] == symbols.ORIGINAL_SHA256


@pytest.mark.parametrize(
    "payload", [b"", b"not a schematic", b"(kicad_sch (lib_symbols))", bytearray(b"not immutable")]
)
def test_candidate_is_rejected_before_parsing(monkeypatch, payload):
    monkeypatch.setattr(symbols, "loads", lambda _: pytest.fail("untrusted source parsed"))
    with pytest.raises(ValueError, match="untrusted_schematic_library_source"):
        symbols.libraries(payload)


def test_independent_source_preserves_pin_numbers_and_rejects_modified_input(monkeypatch):
    # This synthetic source has its own test-only commitment.
    original = b"""(kicad_sch (lib_symbols
      (symbol "PPG:Test" (symbol "Test_1_1" (pin passive line (number "A1"))))
      (symbol "power:Rail" (symbol "Rail_1_1" (pin power_in line (number "1"))))))"""
    monkeypatch.setattr(symbols, "ORIGINAL_SHA256", sha256(original).hexdigest())
    files = symbols.libraries(original)
    assert set(files) == {"PPG.kicad_sym", "power.kicad_sym", "sym-lib-table"}
    table = loads(files["sym-lib-table"].decode())
    assert child(table, "version")[1] == 7
    for library in children(table, "lib"):
        name = child(library, "name")[1]
        filename = name + ".kicad_sym"
        assert child(library, "uri")[1] == "${KIPRJMOD}/" + filename
        root = loads(files[filename].decode())
        assert child(root, "version")[1] == 20251024
        sym = child(root, "symbol")
        assert sym[1] == ("Test" if name == "PPG" else "Rail")
        assert child(child(child(sym, "symbol"), "pin"), "number")[1] == (
            "A1" if name == "PPG" else "1"
        )
    for change in (original.replace(b"A1", b"A9"), original + b"\n"):
        with pytest.raises(ValueError, match="untrusted_schematic_library_source"):
            symbols.libraries(change)
