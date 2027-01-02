"""Populate a deterministic, unconnected stock PCB inside KiCad 9 only."""

import json
from pathlib import Path

PLACES = {
    "J3": (7, 27),
    "J5": (23, 27),
    "U1": (23.4, 12.6),
    "R1": (6.2, 16),
    "R2": (11.6, 14.1),
    "R3": (15.8, 14.1),
    "R4": (11.6, 10.4),
    "R5": (15.8, 10.4),
    "R6": (31, 16),
    "R7": (35.8, 16),
    "R8": (31, 8.8),
    "C1": (31, 12.3),
    "C2": (39.1, 19.25),
}


def populate(request, path):
    import pcbnew as k

    k.KIID.SeedGenerator(715232)
    board = k.BOARD()
    board.SetCopperLayerCount(2)
    parts = request["parts"]

    def point(x, y):
        return k.VECTOR2I_MM(x + 80, y + 60)

    def text(label, x, y, size=0.78):
        d = k.PCB_TEXT(board)
        d.SetText(label)
        d.SetTextSize(k.VECTOR2I_MM(size, size))
        d.SetTextThickness(k.FromMM(0.14))
        d.SetPosition(point(x, y))
        d.SetLayer(k.F_SilkS)
        board.Add(d)

    nets = {}
    for name in sorted({x for p in parts.values() for x in p["nets"]}):
        net = k.NETINFO_ITEM(board, name)
        board.Add(net)
        nets[name] = net
    for ref, item in sorted(parts.items()):
        lib, name = item["footprint"].split(":")
        fp = k.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", name)
        fp.SetFPIDAsString(item["footprint"])
        fp.SetReference(ref)
        fp.SetValue(item["value"])
        for key, value in (("MPN", item["mpn"]), ("Manufacturer", item["manufacturer"])):
            field = k.PCB_FIELD(fp, fp.GetNextFieldId(), key)
            field.SetText(value)
            field.SetVisible(False)
            field.SetLayer(k.F_Fab)
            fp.AddField(field)
        fp.SetSheetfile("board.kicad_sch")
        fp.SetPath(k.KIID_PATH("/" + request["ids"][ref]))
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        x, y = PLACES[ref]
        fp.SetPosition(point(x, y))
        for pad in fp.Pads():
            i = int(pad.GetNumber()) - 1
            pad.SetPinFunction(item["pins"][i])
            pad.SetNet(nets[item["nets"][i]])
        board.Add(fp)
        if not ref.startswith("J"):
            text(ref, x, y - (3.6 if ref == "U1" else 1.55))
    for args in [
        ("COPPERLOOP    /    SENSE", 12.8, 2.9, 1.05),
        ("SIMULATION ONLY", 35.6, 2.9, 0.9),
        ("J3   LEVER", 9.54, 19.25, 0.9),
        ("J5   FIXTURE", 30.62, 19.25, 0.9),
        ("IN", 7, 21),
        ("G", 12.08, 21),
        ("12V", 23, 21),
        ("5V", 28.08, 21),
        ("OUT", 33.16, 21),
        ("G", 38.24, 21),
    ]:
        text(*args)
    edge = k.PCB_SHAPE(board)
    edge.SetShape(k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(point(0, 0))
    edge.SetEnd(point(45, 34))
    edge.SetWidth(k.FromMM(0.05))
    board.Add(edge)
    k.SaveBoard(str(path), board)


if __name__ == "__main__":
    output = Path("board.kicad_pcb")
    populate(json.loads(Path("placement.json").read_text()), output)
    print(output.read_text(), end="")
