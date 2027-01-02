"""Public development qualification only. Not an input to the participant."""

from copy import deepcopy

from ..blind.workorder import canonical
from . import package

P, G, M = "/LED_PWM", "GND", "/MON"


def component(ref, value, nets, x):
    return dict(ref=ref, value=value, nets=nets, x=x, y=130, angle=0 if ref == "TP101" else 180)


def wire(net, points):
    return dict(
        net=net,
        width=0.25,
        layer="F.Cu",
        points=[[p, 130] if not isinstance(p, list) else p for p in points],
    )


def lowpass(r="47k", c="100n"):
    parts = [
        component("R101", r, [P, M], 123.85),
        component("C101", c, [M, G], 114.55),
        component("TP101", "MON", [M], 119.5),
    ]
    tracks = [wire(P, [[124.675, 126.601], 124.675]), wire(M, [123.025, 119.5, 115.5])]
    return dict(parts=parts, tracks=tracks)


def divider():
    d = lowpass("39k", "120n")
    d["parts"][1]["x"] = 110.55
    d["parts"][2]["x"] = 115.5
    d["parts"].append(component("R102", "470k", [M, G], 119.5))
    d["tracks"][1] = wire(M, [123.025, 120.325, [120.325, 128.5], [115.5, 128.5], 115.5, 111.5])
    return d


def overloaded():
    parts = [component("R101", "10k", [P, M], 128.35), component("TP101", "MON", [M], 124.0)]
    points = [[124.675, 126.601], [124.675, 128.25]]
    for k in range(4):
        x = 120.25 - 3.8 * k
        parts.append(component(f"R10{k + 2}", "10k", [P, G], round(x, 3)))
        points.append([round(x + 0.825, 3), 128.25])
    tracks = [
        wire(P, points),
        wire(P, [points[1], [129.175, 128.25], 129.175]),
        wire(M, [127.525, 124.0]),
    ]
    tracks.extend(wire(P, [p, p[0]]) for p in points[2:])
    return dict(parts=parts, tracks=tracks)


def drawings():
    clean = lowpass()
    short = deepcopy(clean)
    short["tracks"].append(wire(M, [115.5, 113.6]))
    return dict(
        lowpass=clean,
        divider=divider(),
        open_circuit=clean | dict(tracks=clean["tracks"][:1]),
        short_circuit=short,
        ripple=lowpass("47k", "22n"),
        slow=lowpass("47k", "330n"),
        nominal=lowpass("39k", "100n"),
        short_current=lowpass("22k", "220n"),
        original_load=overloaded(),
    )


def artifacts(base):
    built = {
        name: package.compile_change(base, canonical(value)) for name, value in drawings().items()
    }
    good = built["lowpass"]
    pcb = base.paths["pcb"]
    original = base.snapshot
    built["unchanged"] = original
    built["scalar_only"] = {
        p: (
            x.replace(b'(property "Value" "4.7u"', b'(property "Value" "1.8u"', 1)
            if p in base.writable()
            else x
        )
        for p, x in original.items()
    }
    built["bill"] = good | {package.ORDER: good[package.ORDER].replace(b",47k,", b",56k,")}
    built["rules"] = good | {base.paths["project"]: b"{}\n"}
    built["untracked"] = good | {
        pcb: good[pcb].replace(b'(property "Value" "4.7u"', b'(property "Value" "1.8u"', 1)
    }
    return built
