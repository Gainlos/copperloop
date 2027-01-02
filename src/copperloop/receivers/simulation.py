"""Native three-channel bench with a shared supply. Input wiring comes from saved pins."""

from ..functional import spice
from ..functional.spec import corners, si


def dc_deck(task, records):
    task.validate({k: v[0] for k, v in records.items()})
    if any(records[p.ref][1:] != (p.a, p.b) for p in task.parts):
        raise ValueError("Unexpected resistor connectivity")
    lines = ["CopperLoop three-channel DC fixture", ".options reltol=1e-8 abstol=1e-14 vntol=1e-11"]
    probes = {}
    index = 0
    for scene in task.scenarios:
        for label, scales in corners(task):
            index += 1
            source = f"Vdrive{index}"
            nodes = {"VIN": f"in{index}", "GND": "0"}
            lines.append(f"{source} in{index} 0 {scene.dc}")
            for port in range(1, 4):
                node = f"out{index}_{port}"
                nodes[f"OUT{port}"] = node
                lines.append(f"Rload{index}_{port} {node} 0 {scene.load_ohm}")
            for ref, (value, a, b) in sorted(records.items()):
                lines.append(f"{ref}_{index} {nodes[a]} {nodes[b]} {si(value) * scales[ref]:.14g}")
            for check in scene.checks:
                key = f"cl{len(probes)}"
                signal = (
                    f"i({source})"
                    if check.signal == "isupply"
                    else f"v({nodes[check.signal[1:].upper()]})"
                )
                lines.append(f".measure tran {key} FIND {signal} AT={check.us}u")
                probes[key] = (scene.key, label, check)
    lines.extend([".tran 0.1u 11u 0 0.1u", ".end", ""])
    return "\n".join(lines), probes


def run(bench, records, out):
    task = bench.circuit
    if bench.dynamic:
        return spice.simulate(task, records, out)
    text, probes = dc_deck(task, records)
    (out / "test.cir").write_text(text, encoding="ascii")
    log = spice._run("-n", "-b", "test.cir", folder=out)
    (out / "simulation.log").write_text(log, encoding="utf8")
    return spice.measurements(log, probes)
