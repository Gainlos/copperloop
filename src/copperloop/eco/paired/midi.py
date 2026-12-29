"""A held-out MIDI4MiSTer board with two fixed back-layer runs and plated terminals."""

from dataclasses import dataclass

from pydantic import TypeAdapter

from ...real.sources import SOURCES
from ...routing.board import GAP, PlatedTerminalCase
from .orders import GRID, LIMIT, PAIRS, PROTOCOL, Launch, Pair


@dataclass(frozen=True)
class MidiPair(Pair):
    @property
    def routes(self):
        return tuple(
            PlatedTerminalCase(c.level, c.objective, c.signal, c.width, c.window, terminal=terminal)
            if terminal
            else c
            for c, terminal in zip(super().routes, (None, "J4.2", None, "J4.3"), strict=True)
        )

    def public(self):
        return dict(
            **TypeAdapter(Pair).dump_python(self, mode="json"),
            protocol=PROTOCOL,
            grid_mm=GRID,
            gap_mm=GAP,
            limit=LIMIT,
            source=SOURCES[self.board]["commit"],
            terminals=[getattr(c, "terminal", None) for c in self.routes],
            prompt=f"移动 R6 和 R7 为测试夹具腾出空间。仅重布正面四条网络，从连接器 J4 的通孔焊盘和原有过孔接入。"
            f"每路总长不超过 {self.length} mm，长度差不超过 {self.skew} mm，窗外铺铜变化不超过 {self.outside} mm²。"
            "保留背面走线、过孔、锁定段、元件方向和其他对象。",
        )


MIDI = MidiPair(
    "E13",
    "midi",
    (("R6", 152.75, 62, 90), ("R7", 154.75, 62, 90)),
    ("Net-(R6-Pad1)", "/MIDI_OUT_2", "Net-(R7-Pad1)", "/MIDI_OUT_3"),
    (150, 56, 164, 66.3),
    ((153.45, 63.53, 154.05, 63.75),),
    0.2,
    4.0,
    19.5,
    0.1,
    (
        Launch(
            "Net-(R6-Pad1)",
            "U1.6",
            (152.75, 64.7636),
            (
                "69e2ea13-b2f3-4caa-ac30-5549546ad65d",
                "7cc2b3da-bc0c-4fa4-9e17-bcc55c10d080",
                "75f2053f-3106-4b44-b719-ab726bd616e2",
                "bfaca05e-0162-4448-812d-b5d1c8498d95",
            ),
        ),
        Launch(
            "Net-(R7-Pad1)",
            "U1.8",
            (154.75, 64.2714),
            (
                "14ee9ad5-ffb3-4154-a800-fc1e15bfe6d5",
                "515a05fd-e146-46d8-a171-8cff413ae155",
            ),
        ),
    ),
)
HOLDOUTS = {MIDI.id: MIDI}
ALL_PAIRS = PAIRS | HOLDOUTS
