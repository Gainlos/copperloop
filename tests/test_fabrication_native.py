from shutil import which

import pytest

from copperloop.expansion import controls
from copperloop.fabrication import audit, export
from copperloop.functional.grade import write_json

pytestmark = pytest.mark.skipif(
    not which("kicad-cli"), reason="Requires KiCad 10 fabrication export"
)


def test_saved_plots_are_bound_to_the_project(tmp_path):
    assert export.version() == "10.0.8"
    case = controls.route("VIN", "820R", "4.7u")
    source = tmp_path / "input.json"
    write_json(source, case)
    folder = tmp_path / "example"
    record = export.run_one("P01", source.read_bytes(), folder)
    actual = audit.load(folder, record, source.read_bytes())
    result = audit.evaluate(actual)
    assert result["drc_clean"] and result["passed"] and result["holes"] == 18
    assert result["graph"]["opens"] == [] and len(result["graph"]["groups"]) == 5
    assert len(audit.stress(export.expected("P01", case), actual["plots"])) == 10
    (folder / "project/cam/submission-B_Mask.gbr").write_bytes(b"M02*\n")
    with pytest.raises(ValueError, match="Changed source files"):
        audit.load(folder, record, source.read_bytes())
