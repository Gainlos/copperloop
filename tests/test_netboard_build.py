"""No local project files or KiCad installation required for these structural tests."""

from collections import Counter
from itertools import product
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.hubeco import layout as l
from copperloop.leverboard import build as fixture
from copperloop.leverboard import parts, runner
from copperloop.netboard import build

SOURCE = (4930, 51000, 10700)
OTHER = (6040, 82000, 43200)
ORIGINAL = ("V5", "GND", "V5")
TOPOLOGIES = tuple(product(("V5", "HIGH", "V12"), ("GND", "LOW"), ("V5", "V12")))


@pytest.fixture(scope="module")
def stock():
    return runner.load(Path("docs/evaluation/v89"))["stock"]


@pytest.fixture(scope="module")
def source(stock):
    # Put each net's test pads on a separate row. The terminal moves change
    # the net assignment, not the original pad or board coordinates.
    nets = sorted({label for labels in parts.NETS.values() for label in labels})
    codes = {name: i for i, name in enumerate(nets, 1)}
    board = ["(kicad_pcb (gr_rect (start 0 0)(end 32 30))"]
    board.extend(f'(net {n} "{label}")' for label, n in codes.items())
    cols = Counter()
    for ref, item in parts.build(stock, SOURCE).items():
        board.append(
            f'(footprint "{item["footprint"]}" (layer "F.Cu")(at 0 0)(path "/dummy")(property "Reference" "{ref}")'
        )
        for name in ("Manufacturer", "MPN", "Value"):
            board.append(f'(property "{name}" "")')
        for n, label in enumerate(item["nets"], 1):
            cols[label] += 1
            board.append(
                f'(pad "{n}" smd rect (at {3 * cols[label]} {3 * codes[label]})(size 0.6 0.6)(net {codes[label]} "{label}"))'
            )
        board.append(")")
    for n in codes.values():
        board.append(
            f'(segment (start 27 {3 * n})(end 28 {3 * n})(width 0.22)(layer "F.Cu")(net {n}))'
        )
        board.append(f"(via (at 28 {3 * n})(size 0.6)(drill 0.3)(net {n}))")
    board.append(")")
    return fixture.project(" ".join(board).encode(), stock, SOURCE)


def test_default_and_component_only(source, stock):
    assert build.generate(source, stock, SOURCE, ORIGINAL) == source
    result = build.generate(source, stock, OTHER, ORIGINAL)
    assert result == fixture.project(source[build.PCB], stock, OTHER)
    assert result["bom.csv"] != source["bom.csv"]


@pytest.mark.parametrize("topology", TOPOLOGIES)
def test_only_requested_nets_change(source, stock, topology):
    pristine = source.copy()
    files = build.generate(source, stock, OTHER, topology)
    assert source == pristine
    normal = fixture.project(source[build.PCB], stock, OTHER)
    assert files.keys() == normal.keys()
    for key in files.keys() - {build.SCHEMATIC, build.PCB}:
        assert files[key] == normal[key]
    sch = sx.loads(files[build.SCHEMATIC].decode())
    baseline = sx.loads(normal[build.SCHEMATIC].decode())
    expected = {
        (121.92, 55.88): topology[0],
        (170.18, 86.36): topology[1],
        (121.92, 86.36): topology[2],
    }
    for tag in l.children(baseline, "global_label"):
        pos = tuple(l.get(tag, "at")[1:3])
        if pos in expected:
            tag[1] = expected.pop(pos)
    assert not expected and sch == baseline
    board = sx.loads(files[build.PCB].decode())
    bars = sx.loads(normal[build.PCB].decode())
    codes = {node[2]: node[1] for node in l.children(bars, "net")}
    edited = set()
    for ref, pin, target in zip(("R4", "R7", "R6"), ("1", "2", "1"), topology, strict=True):
        pad = l.named(l.refs(bars, "footprint")[ref], "pad")[pin]
        net = l.get(pad, "net")
        if net[2] != target:
            edited.update((net[1], codes[target]))
        net[1:] = [codes[target], target]

    def retained(doc):
        return [
            v
            for v in doc
            if not (
                isinstance(v, list)
                and str(v[0]) in ("segment", "via")
                and l.get(v, "net")[1] in edited
            )
        ]

    assert retained(board) == retained(bars)
    new = [s for s in l.children(board, "segment") if l.get(s, "net")[1] in edited]
    assert {l.get(s, "net")[1] for s in new} == edited
    assert all(l.get(s, "layer")[1] in ("F.Cu", "B.Cu") for s in new)
    assert all(not (l.get(s, "start")[1] == 27 and l.get(s, "end")[1] == 28) for s in new)


@pytest.mark.parametrize(
    "bad",
    (("GND", "GND", "V5"), ("V12", "V12", "V5"), ("V5", "LOW", "HIGH"), ("V5", "LOW"), None, "V12"),
)
def test_blocked_topology(source, stock, bad):
    with pytest.raises(ValueError):
        build.generate(source, stock, SOURCE, bad)


@pytest.mark.parametrize(
    "bad", ((4930, 51000), (4930, 51000, False), (4930, 51000, 10_700.0), (4900, 51000, 10700))
)
def test_blocked_design(source, stock, bad):
    with pytest.raises(ValueError):
        build.generate(source, stock, bad, ORIGINAL)


@pytest.mark.parametrize(
    "key", ("bom.csv", "Sense.kicad_sym", "sym-lib-table", "board.kicad_sch", "board.kicad_pro")
)
def test_inconsistent_fixture(source, stock, key):
    with pytest.raises(ValueError, match="source fixture"):
        build.generate({**source, key: b""}, stock, SOURCE, ORIGINAL)


def test_reject_prior_terminal_edit(source, stock):
    old = sx.loads(source[build.PCB].decode())
    pad = l.named(l.refs(old, "footprint")["R4"], "pad")["1"]
    l.get(pad, "net")[2] = "HIGH"
    with pytest.raises(ValueError, match="source wiring"):
        build.generate({**source, build.PCB: l.encoded(old)}, stock, SOURCE, ORIGINAL)
