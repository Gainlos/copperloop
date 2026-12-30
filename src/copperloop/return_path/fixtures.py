"""A two-layer coupon with front signal pads and two solid, plated ground terminals."""

from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from sexpdata import dumps, loads

from ..board import read_board, refill
from ..real.dataset import error_counts

PROTOCOL = "return-path-0.8.0"
SIGNAL = "CLK"
PLANE = "GND"
LAYER = "B.Cu"
ENDS = ((104, 95), (144, 95))
ANCHORS = ((104, 104), (144, 104))
WINDOW = (103, 85, 145, 101)
WIDTH = 0.25
LIMIT = 46.0
MARGIN = 0.5
MAX_ATTEMPTS = 4
Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class Coupon:
    title: str
    holes: tuple[Rect, ...] = ()
    island: Rect | None = None


CASES = {
    "R01": Coupon("单处开窗", ((121, 88, 127, 96),)),
    "R02": Coupon("反向开窗", ((121, 94, 127, 102),)),
    "R03": Coupon("两处窄缝", ((117, 89, 118, 96), (129, 89, 130.5, 96))),
    "R04": Coupon("贴近铜边", ((120, 95, 128, 98.75),)),
    "R05": Coupon("同名孤岛", ((118, 88, 130, 96),), (119, 89, 129, 93)),
    "R06": Coupon("完整参考面"),
    "R07": Coupon("弯折处缺口", ((112, 90, 116, 96),)),
    "R08": Coupon("交错开窗", ((111, 82, 115, 96.5), (130, 93.5, 134, 108))),
}


def uid(name):
    return str(uuid5(NAMESPACE_URL, "copperloop/return/" + name))


def polygon(rect):
    a, b, x, y = rect
    return f"(polygon (pts (xy {a} {b}) (xy {x} {b}) (xy {x} {y}) (xy {a} {y})))"


def zone(name, rect, holes):
    return f"""
    (zone (net 1) (net_name "GND") (layer "B.Cu") (uuid "{uid(name)}")
      (hatch edge 0.5) (connect_pads yes (clearance 0.2))
      (min_thickness 0.2)
      (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3) (island_removal_mode 1))
      {polygon(rect)} {" ".join(map(polygon, holes))})"""


def fixture(case):
    text = f"""(kicad_pcb (version 20240108) (generator "copperloop")
    (general (thickness 1.6)) (paper "A4")
    (layers (0 "F.Cu" signal) (31 "B.Cu" signal)
      (36 "B.SilkS" user "B.Silkscreen") (37 "F.SilkS" user "F.Silkscreen")
      (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user))
    (setup (pad_to_mask_clearance 0))
    (net 0 "") (net 1 "GND") (net 2 "CLK")
    (gr_rect (start 100 80) (end 148 110) (stroke (width 0.05) (type default))
      (fill none) (layer "Edge.Cuts") (uuid "{uid("edge")}"))
    """
    for i, ((x, y), (gx, gy)) in enumerate(zip(ENDS, ANCHORS, strict=True), 1):
        text += f"""
        (footprint "CL-RP" (layer "F.Cu") (uuid "{uid(f"J{i}")}") (at {x} {y})
          (property "Reference" "J{i}" (at 0 -2) (layer "F.SilkS") (uuid "{uid(f"ref{i}")}")
            (effects (font (size 1 1) (thickness 0.15))))
          (attr through_hole)
          (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask")
            (net 2 "CLK") (uuid "{uid(f"clk{i}")}"))
          (pad "2" thru_hole circle (at {gx - x} {gy - y}) (size 1.8 1.8) (drill 0.9)
            (layers "*.Cu" "*.Mask") (net 1 "GND") (uuid "{uid(f"gnd{i}")}")))"""
    text += zone("ground", (101, 81, 147, 109), case.holes)
    if case.island:
        text += zone("island", case.island, [])
    return text + ")\n"


def export(case, folder):
    folder.mkdir(parents=True, exist_ok=True)
    before = folder / "before.kicad_pcb"
    with before.open("x") as f:
        f.write(fixture(case))
    drc = refill(before)
    if error_counts(drc) != (0, 1):
        raise ValueError("Expected exactly one open CLK connection before routing")
    return before


def submit(before, dest, points):
    root = read_board(before)
    for i, ((x, y), (a, b)) in enumerate(zip(points, points[1:], strict=False)):
        root.append(
            loads(
                f"(segment (start {x} {y}) (end {a} {b}) (width {WIDTH}) "
                f'(layer "F.Cu") (net "CLK") (uuid "{uid(f"clk-trace-{i}")}"))'
            )
        )
    with dest.open("x") as f:
        f.write(dumps(root))


def controls():
    for arm, y in [("north", 91), ("south", 99)]:
        yield arm, [ENDS[0], (110, 95), (114, y), (134, y), (138, 95), ENDS[1]]
