"""Generate editable, stock land patterns, explicit returns and paired sense traces."""

from pathlib import Path

COPPER = (
    ("F.Cu", 0.035),
    ("dielectric 1", 0.2),
    ("In1.Cu", 0.018),
    ("dielectric 2", 1.094),
    ("In2.Cu", 0.018),
    ("dielectric 3", 0.2),
    ("B.Cu", 0.035),
)


def stackup():
    rows = ["(stackup"]
    for name, mm in COPPER:
        if name.endswith(".Cu"):
            data = '(type "copper")'
        else:
            kind = "core" if name.endswith("2") else "prepreg"
            data = f'(type "{kind}") (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02)'
        rows.append(f'(layer "{name}" {data} (thickness {mm}))')
    return "\n".join(rows + ['(copper_finish "None"))'])


def route(wire, via):
    wire("VIN", 1.4, (5, 10.73), (10.4, 10.73))
    wire("VIN", 0.65, (10.4, 10.73), (12.8625, 10.73))
    wire("VIN", 0.85, (10.4, 10.73), (10.4, 9.475))
    wire("VIN", 0.26, (12.8625, 12.63), (10.05, 12.63), (9.4, 11.98), (9.4, 10.73))
    wire("GND", 0.52, (12.8625, 11.68), (11.32, 11.68))
    via("GND", 11.32, 11.68)
    wire("VOUT", 0.67, (15.1375, 10.73), (16.55, 10.73))
    wire("VOUT", 1.45, (16.55, 10.73), (45, 10.73))
    for x in (16.55, 19.55, 23.2, 27.1, 36, 42.4):
        via("VOUT", x, 10.73)
    for x in (10.4, 17.8, 21.4, 25):
        wire("GND", 0.85, (x, 6.525), (x, 5.05))
        via("GND", x, 5.05)
        if x != 10.4:
            wire("VOUT", 0.9, (x, 9.475), (x, 10.73))
    wire("SENSE", 1.20, (45, 13.27), (40.1625, 13.27))
    wire("GND", 1.05, (38.3375, 13.27), (35, 13.27))
    via("GND", 35, 13.27)
    via("GND", 36.95, 13.27)
    # Return the sense input to the shunt pad. No via on either pickoff.
    wire("GND", 0.20, (36.15, 16.25), (37.1, 16.25), (38.3375, 15.0125), (38.3375, 13.27))
    wire("SENSE", 0.20, (36.15, 16.75), (38.425, 16.75), (40.1625, 15.0125), (40.1625, 13.27))
    wire("GND", 0.21, (36.15, 17.25), (37.55, 17.25))
    wire("GND", 0.21, (36.15, 18.25), (37.15, 18.25), (37.55, 17.85))
    wire("GND", 0.28, (37.55, 17.25), (37.55, 17.85))
    via("GND", 37.55, 17.7)
    wire("VOUT", 0.23, (31.85, 17.25), (30.30, 17.25), (29.65, 16.6), (28.5, 16.6))
    via("VOUT", 28.5, 16.6)
    wire("GND", 0.4, (29.65, 15.05), (29.65, 14))
    via("GND", 29.65, 14)
    wire(
        "SDA",
        0.20,
        (31.85, 17.75),
        (27.5, 17.75),
        (26.4225, 16.6725),
        (22.30, 16.6725),
        (20.7875, 15.16),
        (19.5, 15.16),
    )
    wire(
        "SCL",
        0.20,
        (31.85, 18.25),
        (27.5, 18.25),
        (26.7025, 19.0475),
        (22.30, 19.0475),
        (20.9525, 17.70),
        (19.5, 17.7),
    )
    for y, yy in [(13.7475, 12.65), (21.9725, 23.04)]:
        wire("VOUT", 0.32, (25, y), (25, yy))
        via("VOUT", 25, yy)


def board(file: Path, parts, sites, uid):
    import pcbnew as k

    k.KIID.SeedGenerator(712501)
    pcb = k.BOARD()
    pcb.SetCopperLayerCount(4)

    def pt(x, y):
        return k.VECTOR2I_MM(x + 80, y + 70)

    nets = {}
    for name in sorted({n for v in parts.values() for n in v["nets"] if n}):
        n = k.NETINFO_ITEM(pcb, name)
        pcb.Add(n)
        nets[name] = n

    def wire(name, width, *points):
        for a, b in zip(points, points[1:], strict=False):
            item = k.PCB_TRACK(pcb)
            item.SetStart(pt(*a))
            item.SetEnd(pt(*b))
            item.SetLayer(k.F_Cu)
            item.SetWidth(k.FromMM(width))
            item.SetNet(nets[name])
            pcb.Add(item)

    def via(name, x, y):
        item = k.PCB_VIA(pcb)
        item.SetPosition(pt(x, y))
        item.SetWidth(k.FromMM(0.7))
        item.SetDrill(k.FromMM(0.32))
        item.SetLayerPair(k.F_Cu, k.B_Cu)
        item.SetNet(nets[name])
        pcb.Add(item)

    def label(text, x, y, h=0.8):
        p = k.PCB_TEXT(pcb)
        p.SetText(text)
        p.SetTextSize(k.VECTOR2I_MM(h, h))
        p.SetTextThickness(k.FromMM(0.14))
        p.SetPosition(pt(x, y))
        p.SetLayer(k.F_SilkS)
        pcb.Add(p)

    for ref, part in parts.items():
        lib, style = part["footprint"].split(":")
        f = k.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", style)
        f.SetFPIDAsString(part["footprint"])
        f.SetReference(ref)
        f.SetValue(part["mpn"])
        order = k.PCB_FIELD(f, f.GetNextFieldId(), "MPN")
        order.SetText(part["mpn"])
        order.SetVisible(False)
        order.SetLayer(k.F_Fab)
        f.AddField(order)
        f.SetSheetfile("dock.kicad_sch")
        f.SetPath(k.KIID_PATH("/" + uid(ref)))
        f.Reference().SetVisible(False)
        f.Value().SetVisible(False)
        x, y, angle, *_ = sites[ref]
        f.SetPosition(pt(x, y))
        f.SetOrientationDegrees(angle)
        for p in f.Pads():
            i = int(p.GetNumber()) - 1
            pin = part["pins"][i]
            p.SetPinFunction(pin)
            n = part["nets"][i]
            if not n:
                clean = pin.replace("/", "{slash}")
                n = f"unconnected-({ref}-{clean}-Pad{i + 1})"
                nets[n] = k.NETINFO_ITEM(pcb, n)
                pcb.Add(nets[n])
            p.SetNet(nets[n])
        pcb.Add(f)

    edge = k.PCB_SHAPE(pcb)
    edge.SetShape(k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(pt(0, 0))
    edge.SetEnd(pt(50, 24))
    edge.SetWidth(k.FromMM(0.05))
    pcb.Add(edge)
    route(wire, via)
    for layer, name in [(k.In1_Cu, "GND"), (k.In2_Cu, "VOUT"), (k.B_Cu, "GND")]:
        z = k.ZONE(pcb)
        z.SetLayer(layer)
        z.SetNet(nets[name])
        z.SetPadConnection(k.ZONE_CONNECTION_FULL)
        z.SetLocalClearance(k.FromMM(0.24))
        z.SetMinThickness(k.FromMM(0.2))
        for xy in [(0.55, 0.55), (49.45, 0.55), (49.45, 23.45), (0.55, 23.45)]:
            z.AppendCorner(pt(*xy), -1)
        pcb.Add(z)
    for args in [
        ("DOCK   /   01", 6.8, 2.4, 1.1),
        ("3V3     CURRENT MONITOR", 37.8, 3.23, 0.96),
        ("J1   IN", 4.85, 7.25),
        ("J2   PEN", 45, 7.25),
        ("+", 2.35, 10.73, 1),
        ("-", 2.35, 13.27, 1),
        ("+", 47.65, 10.73, 1),
        ("-", 47.65, 13.27, 1),
        ("J3", 19.5, 22.62),
        ("SDA", 15.9, 15.16),
        ("SCL", 15.9, 17.7),
        ("GND", 15.9, 20.24),
        ("C1", 10.4, 4),
        ("C2", 17.8, 4),
        ("C3", 21.4, 4),
        ("C4", 25, 4),
        ("C5", 29.65, 12.9),
        ("U1", 14, 8.1),
        ("U2", 34, 20.4),
        ("R1", 39.25, 11.45),
        ("R2", 22.52, 14.28),
        ("R3", 22.5, 21.1),
        ("I2C   48h", 6, 20.15, 0.9),
        ("0.2R    /    12 BIT", 40.8, 22.1, 0.8),
    ]:
        label(*args)
    k.SaveBoard(str(file), pcb)
    text = file.read_text()
    if "(stackup" in text or text.count("(setup") != 1:
        raise ValueError("unexpected board template")
    file.write_text(text.replace("(setup", "(setup\n" + stackup(), 1))
    fresh = k.LoadBoard(str(file))
    k.ZONE_FILLER(fresh).Fill(fresh.Zones())
    k.SaveBoard(str(file), fresh)
