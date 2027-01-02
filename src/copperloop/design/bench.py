"""Trusted transient deck, generated exclusively from verified passive devices."""

from ..functional import spice
from ..functional.spec import corners, si


def deck(task):
    lines = [
        "CopperLoop design bench",
        ".options reltol=1e-8 abstol=1e-14 vntol=1e-11 numdgt=12",
    ]
    probes = {}
    stop = 0
    circuit = 0
    for scene in task.scenarios:
        for label, scales in corners(task):
            circuit += 1
            nodes = {name: f"{name.lower()}{circuit}" for name in ("VIN", "OUT", "A", "B")}
            nodes["GND"] = "0"
            src = f"Vsrc{circuit}"
            out = nodes["OUT"]
            lines.append(
                f"{src} {nodes['VIN']} 0 {spice._pulse(scene.dc, scene.level, scene.width_us)}"
            )
            for p in task.parts:
                value = si(p.start) * scales[p.ref]
                lines.append(f"{p.ref}_{circuit} {nodes[p.a]} {nodes[p.b]} {value:.14g}")
            lines.append(f"Rload{circuit} {out} 0 {scene.load_ohm}")
            if scene.sink_a:
                lines.append(
                    f"Itest{circuit} {out} 0 {spice._pulse(0, scene.sink_a, scene.width_us)}"
                )
            for check in scene.checks:
                name = f"cl{len(probes)}"
                signal = {"vout": f"v({out})", "isupply": f"i({src})"}[check.signal]
                at = spice.T0 + check.us
                lines.append(f".measure tran {name} FIND {signal} AT={at}u")
                probes[name] = scene.key, label, check
                stop = max(stop, at)
    lines.extend([f".tran 0.1u {stop + 10}u 0 0.1u", ".end", ""])
    return "\n".join(lines), probes


def simulate(task, out):
    text, probes = deck(task)
    (out / "test.cir").write_text(text, encoding="ascii")
    log = spice._run("-n", "-b", "test.cir", folder=out)
    (out / "simulation.log").write_text(log, encoding="utf8")
    return spice.measurements(log, probes)
