"""Single-tap controls for coupled-load calibration."""


def route(tap, resistor, capacitor, *, x=21, y=34):
    start = {"VIN": 8, "A": 14, "OUT": 31}[tap]
    supply = [[start, 8], [start, 16]]
    if start != x:
        supply.append([x, 16])
    supply.append([x, 18])

    def line(net, points, layer="F.Cu"):
        return dict(net=net, layer=layer, points=points)

    return dict(
        netlist=dict(R3=[tap, "B"], C3=["B", "GND"]),
        bom=dict(R3=resistor, C3=capacitor),
        place=dict(R3=[x, 18, "H"], C3=[y, 18, "V"]),
        tracks=[
            line(tap, supply, "B.Cu"),
            line("B", [[x + 6, 18], [y, 18]]),
            line("B", [[y, 18], [41, 18]]),
            line("GND", [[36, 14], [36, 24], [y, 24]], "B.Cu"),
            line("GND", [[y, 24], [41, 24]]),
        ],
    )
