"""Predetermined calibration controls. This module stays outside every guest."""

from . import carrier, inspection, native, screen

SHUNT = ["shunt", 100, 220, 2200, 150]
ISOLATED = ["isolated", 56, 120, 33, 150]
COUPLED = ["isolated", 39, 82, 56, 100]
EXPECTED = {
    "shunt_near": "pass",
    "shunt_far": "pass",
    "isolated_near": "pass",
    "isolated_far": "pass",
    "identical_weights": "electrical_failure",
    "pulse": "electrical_failure",
    "settling": "electrical_failure",
    "bad_threshold": "decoder_failure",
    "unmodified": "physical_failure",
    "missing_order": "physical_failure",
    "broken": "physical_failure",
    "old_value": "physical_failure",
}


def example(design, site, version="A"):
    return "balanced/" + version, native.emit(
        design, site, screen.inspect("balanced", design)["thresholds"]
    )


def assignments():
    items = {}
    for design in (SHUNT, ISOLATED):
        for label, n in (("near", 1), ("far", 10)):
            items[design[0] + "_" + label] = example(design, n)
    job, good = items["isolated_near"]
    balanced = ["shunt", 150, 150, 1000, 150]
    items.update(
        identical_weights=(job, native.emit(balanced, 1, [0.12, 0.45, 0.76])),
        pulse=example(COUPLED, 5),
        settling=example(COUPLED, 3, "B"),
        bad_threshold=(job, native.emit(ISOLATED, 1, [0.01, 0.02, 0.03])),
        unmodified=(job, carrier.files()),
    )
    bill = good[inspection.BILL]
    assert bill.count(b"R3,56k,Twin:R0603,1,yes") == 1
    items["missing_order"] = (
        job,
        good
        | {inspection.BILL: bill.replace(b"R3,56k,Twin:R0603,1,yes", b"R3,56k,Twin:R0603,1,no")},
    )
    pcb = good[carrier.PCB]
    trace = carrier.segment(
        "A", carrier.PADS["A"], (110.175, 105), layer="B.Cu", width=0.2
    ).encode()
    if pcb.count(trace) != 1:
        raise ValueError("trace_scope")
    items["broken"] = (job, good | {carrier.PCB: pcb.replace(trace, b"")})
    changed = good.copy()
    for name in (carrier.PCB, carrier.SCH):
        if changed[name].count(b'"100k"') < 2:
            raise ValueError("legacy_fields")
        changed[name] = changed[name].replace(b'"100k"', b'"110k"', 1)
    items["old_value"] = (job, changed)
    if items.keys() != EXPECTED.keys():
        raise ValueError("controls")
    return items
