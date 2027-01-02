"""Generate the actual delivered pour in the same isolated KiCad 9 library."""

import sys
from pathlib import Path


def refill():
    import pcbnew as k

    k.KIID.SeedGenerator(716502)
    path = Path("board.kicad_pcb")
    pcb = k.LoadBoard(str(path))
    for zone in pcb.Zones():
        zone.UnFill()
    k.ZONE_FILLER(pcb).Fill(pcb.Zones())
    k.SaveBoard(str(path), pcb)
    sys.stdout.buffer.write(path.read_bytes())


if __name__ == "__main__":
    refill()
