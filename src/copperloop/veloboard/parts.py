"""Integrate four fixed, previously measured subcircuits without retuning them."""

from ..leverboard import parts as p
from ..leverboard import runner as lever
from ..lightlab import runner as lamp
from ..railbench import runner as rail
from ..revision import core
from ..surgelab import runner as surge
from ..transferlab.contract import need

PARENTS = [lever.LOCK, lamp.LOCK, surge.LOCK, rail.LOCK]
PROBES = ("VIN", "V12", "V5", "LEVER", "I_LED", "GND")
VALUES = dict(
    R9="620",
    R10="0R5",
    R11="2.23k",
    R12="560",
    R13="2k",
    R15="1k",
    R16="4.7k",
    R17="1M",
    R18="82k",
    R19="100k",
    R20="453k",
    R21="51k",
    R22="453k",
    R23="82k",
    C3="4.7u",
    C4="100n",
    C5="1u",
    C6="2.2u",
    C7="2.2u",
    C8="2.2n",
    C9="22u",
    C10="22u",
    C11="2.2n",
    C12="56p",
    C13="4.7u",
    C14="4.7u",
    L1="330u",
    L2="68u",
    TH1="10k NTC",
)


def assemble(base, jack):
    selector = lever.load(base / "v89")
    items = p.build(selector["stock"], (4930, 51000, 10700))
    del items["J5"]
    lamps, _ = lamp.load(base / "v92")
    front, _, protect = surge.load(base / "v95")
    supplies, _ = rail.load(base / "v96")
    need(
        front["result"]["selected"] == "bias10" and supplies["result"]["selected"] == [51000, 2200],
        "selection",
    )
    groups = [
        (lamps["circuits"]["joint"], core._read_record(base / "v92/palette.json")["stock"]),
        (protect["graphs"]["bias10"], protect["stock"]),
        (supplies["graph"], core._read_record(base / "v96/catalog.json")["stock"]),
        ({"J2": {"mpn": "1715734", "nets": ["V12", "V5", "GND"]}}, {"1715734": jack}),
    ]
    for graph, stock in groups:
        for ref, val in graph.items():
            b = stock[val["mpn"]]
            need(ref not in items and len(b["pins"]) == len(val["nets"]), "incompatible graph")
            items[ref] = dict(
                **val,
                value=VALUES.get(ref, val["mpn"]),
                manufacturer=b["manufacturer"],
                footprint=b["footprint"],
                pins=b["pins"],
            )
    for i, n in enumerate(PROBES, 1):
        items[f"TP{i}"] = dict(
            mpn="DNP",
            value=n,
            manufacturer="N/A",
            footprint="TestPoint:TestPoint_Pad_D1.5mm",
            pins=["TP"],
            nets=[n],
        )
    need(len(items) == 60 and sum(len(p["pins"]) for p in items.values()) == 140, "assembly")
    return items
