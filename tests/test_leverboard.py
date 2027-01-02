import copy
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.blind.workorder import digest
from copperloop.docking.contract import pin
from copperloop.hubeco import layout
from copperloop.leverboard import build, controls, parts, readback, runner, sheet
from copperloop.leverlab import fixture as f
from copperloop.revision import core

ROOT = Path("docs/evaluation/v89")


@pytest.fixture(scope="module")
def doc():
    return runner.load(ROOT)


def test_integrity(doc):
    result = runner.summary(doc)
    assert doc["driver"] == digest(Path("ci/leverboard.py").read_bytes())
    assert result["functional"] == 2 and result["versions"] == 5
    assert result["length_mm"] == 236.822 and result["vias"] == 11 and result["segments"] == 79
    assert result["warnings"] == {"9.0.8": {}, "10.0.8": {"lib_footprint_mismatch": 13}}
    assert len(doc["controls"]) == 10
    assert len(readback.EXPECTED) == 34


@pytest.mark.parametrize("design", f.PROBES)
def test_generated_parts_agree(doc, design):
    entry = doc["measured"]["deliveries"][pin(design)]["checked"]
    stock = doc["stock"]
    items = parts.build(stock, design)
    files = {**sheet.render(items), "board.kicad_pro": build.pro(), "bom.csv": parts.bom(items)}
    assert all(entry["files"][k] == digest(v) for k, v in files.items())
    assert readback.bill(files["bom.csv"], stock)[0] == design
    assert len(layout.children(sx.loads(files["board.kicad_sch"].decode()), "symbol")) == 13
    expected = sorted(
        [[net, ref, str(i)] for ref, v in items.items() for i, net in enumerate(v["nets"], 1)]
    )
    assert expected == readback.EXPECTED


def specimen(stock):
    # Small structural stand-in. No KiCad checks or stored stock geometry.
    items = parts.build(stock, f.PROBES[2])
    nets = {n: i for i, n in enumerate(readback.PINS, 1)}
    board = [
        '(kicad_pcb (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) (general (thickness 1.6))',
        "(gr_rect (start 80 60)(end 125 94)) (segment(start 1 1)(end 3 3))",
    ]
    board.extend(f'(net {i} "{k}")' for k, i in nets.items())
    for name, part in items.items():
        board.append(f'(footprint "{part["footprint"]}" (path "/")')
        for field, v in (("Reference", name), ("Value", ""), ("MPN", ""), ("Manufacturer", "")):
            board.append(f'(property "{field}" "{v}")')
        for i, (net, func) in enumerate(zip(part["nets"], part["pins"], strict=True), 1):
            board.append(f'(pad "{i}" smd rect(net {nets[net]} "{net}")(pinfunction "{func}"))')
        board.append(")")
    return build.project((" ".join(board) + ")").encode(), stock, f.PROBES[2])


def test_negatives_and_non_target_content(doc):
    stock = doc["stock"]
    files = specimen(stock)
    assert controls.run(files, stock) == doc["controls"]
    assert controls.run(files, stock)["opposite_inputs"] == "wiring"
    for d in f.PROBES:
        variant = build.project(files["board.kicad_pcb"], stock, d)
        assert readback.inspect(variant, stock, files)["selection"]["design"] == d


@pytest.mark.parametrize(
    "key,value",
    [
        ("refilled", False),
        ("pinout", "other"),
        ("parity", 1),
        ("opens", 1),
        ("errors", ["x"]),
        ("connections", 33),
        ("components", 12),
        ("gerbers", []),
    ],
)
def test_reject_bad_native(key, value, doc):
    record = copy.deepcopy(doc["measured"]["deliveries"][pin(f.PROBES[1])]["reports"])
    record[0][key] = value
    with pytest.raises(ValueError):
        readback.native(record)


def test_no_implied_physical_proof(doc, tmp_path):
    core._write_snapshot(tmp_path / "model", specimen(doc["stock"]))
    with pytest.raises(ValueError):
        runner.saved(doc, tmp_path / "model", 2)
