"""Deterministic stock footprints, upright mates, and front access on a new board."""

import json
from pathlib import Path

WIDTH, HEIGHT = 86.5, 51.5
PLACES = {
    "J1": (6.5, 45.9),
    "J2": (30.7, 45.9),
    "J3": (55.4, 45.9),
    "J4": (74.8, 45.9),
    # series input, protection, and connector
    "Q1": (5.6, 16.0),
    "D2": (4.8, 33.8),
    "D3": (4.8, 7.7),
    "D4": (12.5, 23.8),
    "C5": (5.5, 23.8),
    "R15": (7.9, 28.7),
    "R16": (14.0, 29.0),
    "C6": (21.3, 11.55),
    "C7": (22.2, 16.0),
    # regulator and injection network
    "U5": (29, 13.8),
    "R17": (21.1, 20.1),
    "R18": (21.1, 23.2),
    "R19": (26.6, 20.1),
    "C8": (34.4, 12.1),
    "L2": (43.4, 12.0),
    "R22": (34.2, 17.45),
    "C11": (36.4, 20.1),
    "C12": (32.0, 20.1),
    "R20": (32.0, 23.1),
    "R21": (36.4, 23.1),
    "R23": (30.7, 7.1),
    "C9": (43, 22.5),
    "C10": (48.6, 22.5),
    "U6": (36.8, 30.1),
    "C13": (31.4, 30.1),
    "C14": (42.1, 30.1),
    # sensor and two thresholds
    "U1": (56.7, 25.4),
    "C1": (59.1, 20.0),
    "C2": (54.2, 20.0),
    "R1": (53.1, 34.1),
    "R2": (53.1, 31.0),
    "R3": (57.8, 31.0),
    "R4": (54.2, 12.6),
    "R5": (54.2, 16.2),
    "R6": (59.1, 12.6),
    "R7": (59.1, 16.2),
    "R8": (62.9, 25.4),
    # setpoints and selectors
    "U4": (65.9, 8.6),
    "R9": (60.7, 7.5),
    "R11": (65.9, 13.1),
    "R12": (65.9, 16.1),
    "R13": (71.5, 8.7),
    "TH1": (77.1, 8.7),
    "U3": (70.9, 16.1),
    "C4": (76.3, 16.1),
    # lamp switching loop
    "U2": (73.6, 24.9),
    "D1": (70.8, 21.0),
    "C3": (78.7, 21.0),
    "R10": (78.7, 29.8),
    "L1": (68.6, 31.6),
    # surface probe points
    "TP1": (19.1, 34.2),
    "TP2": (25.5, 34.2),
    "TP3": (46.1, 34.2),
    "TP4": (58, 34.2),
    "TP5": (82.6, 34.2),
    "TP6": (82.6, 8.7),
}


def populate(request, path):
    import pcbnew as k

    k.KIID.SeedGenerator(716501)
    board = k.BOARD()
    board.SetCopperLayerCount(2)
    parts = request["parts"]

    def point(x, y):
        return k.VECTOR2I_MM(x + 80, y + 60)

    def text(label, x, y, size=0.82):
        d = k.PCB_TEXT(board)
        d.SetText(label)
        d.SetTextSize(k.VECTOR2I_MM(size, size))
        d.SetTextThickness(k.FromMM(0.135 if size < 1 else 0.18))
        d.SetPosition(point(x, y))
        d.SetLayer(k.F_SilkS)
        board.Add(d)

    nets = {}
    for name in sorted({x for p in parts.values() for x in p["nets"]}):
        net = k.NETINFO_ITEM(board, name)
        board.Add(net)
        nets[name] = net
    if set(PLACES) != set(parts):
        raise ValueError("coverage")
    for ref, item in sorted(parts.items()):
        lib, name = item["footprint"].split(":")
        fp = k.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", name)
        fp.SetFPIDAsString(item["footprint"])
        fp.SetReference(ref)
        fp.SetValue(item["value"])
        if ref == "L1":
            fp.GetFieldByName("Datasheet").SetText("")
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
        if ref.startswith("TP"):
            fp.SetAttributes(fp.GetAttributes() | k.FP_EXCLUDE_FROM_BOM)
        fp.SetPosition(point(*PLACES[ref]))
        for pad in fp.Pads():
            if not pad.GetNumber():
                continue
            i = int(pad.GetNumber()) - 1
            pad.SetPinFunction(item["pins"][i])
            pad.SetNet(nets[item["nets"][i]])
        board.Add(fp)
    for args in [
        ("COPPERLOOP   /   VP-AUX", 14.5, 2.4, 1.04),
        ("02   POWER", 35, 2.4),
        ("03   SENSE", 55, 2.4),
        ("04   LAMP", 73.4, 2.4),
        ("01  INPUT", 7.5, 11.2),
        ("J1   BATTERY", 9, 37.6),
        ("J2   AUX", 35.8, 37.6),
        ("J3   LEVER", 57.9, 37.6),
        ("J4   LAMP", 77.3, 37.6),
        ("+", 6.5, 39.2),
        ("-", 11.58, 39.2),
        ("12V", 30.7, 39.2),
        ("5V", 35.78, 39.2),
        ("G", 40.86, 39.2),
        ("S", 55.4, 39.2),
        ("G", 60.48, 39.2),
        ("A", 74.8, 39.2),
        ("K", 79.88, 39.2),
        ("SIM ONLY", 20.45, 48.3, 1.0),
        ("v1.16", 48.4, 48.3),
        ("TP1", 19.1, 32.1),
        ("TP2", 25.5, 32.1),
        ("TP3", 46.1, 32.1),
        ("TP4", 61.5, 34.2),
        ("TP5", 82.6, 32.1),
        ("TP6", 82.6, 6.3),
    ]:
        text(*args)
    edge = k.PCB_SHAPE(board)
    edge.SetShape(k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(point(0, 0))
    edge.SetEnd(point(WIDTH, HEIGHT))
    edge.SetWidth(k.FromMM(0.05))
    board.Add(edge)
    k.SaveBoard(str(path), board)


if __name__ == "__main__":
    output = Path("board.kicad_pcb")
    populate(json.loads(Path("placement.json").read_text()), output)
    print(output.read_text(), end="")
