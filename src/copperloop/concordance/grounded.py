"""Single-sheet global GND evidence for the frozen second reader.

Only the schematic check changes. No IO, native tools, generated source, or
mutation of the frozen module or input snapshots.
"""

import re
from collections import Counter

from sexpdata import Symbol

from copperloop.secondread import judge as base
from copperloop.secondread.judge import children, one, properties, scope, value, verify


def _ground_pin(obj, lib, libs):
    """Resolve one declared global ground to its actual, transformed pin."""
    verify(lib is not None, "ground_missing_definition")
    verify(not children(lib, "extends"), "ground_inherited")
    verify(children(lib, "power") == [[Symbol("power"), Symbol("global")]], "ground_scope")
    spec, actual = properties(lib), properties(obj)
    verify(spec.get("Value") == actual.get("Value") == "GND", "ground_value")
    for source in (lib, obj):
        verify(
            all(p[2] == "GND" for p in children(source, "property") if p[1] == "Value"),
            "ground_value",
        )
    prefix, ref = spec.get("Reference", ""), actual.get("Reference", "")
    verify(
        re.fullmatch(r"#[A-Za-z_][A-Za-z_0-9-]*", prefix)
        and re.fullmatch(re.escape(prefix) + r"[0-9]+", ref),
        "ground_reference",
    )
    verify(not actual.get("Footprint") and not spec.get("Footprint"), "ground_footprint")
    verify(value(obj, "unit", 1) == 1 and not children(obj, "lib_name"), "ground_binding")
    records = children(obj, "instances")
    verify(len(records) <= 1, "ground_instance")
    for record in records:
        paths = [p for project in children(record, "project") for p in children(project, "path")]
        verify(
            paths and all(value(p, "reference") == ref and value(p, "unit", 1) == 1 for p in paths),
            "ground_instance",
        )
    units = children(lib, "symbol")
    verify(not any(children(unit, "symbol") for unit in units), "ground_nested_unit")
    pins = [p for unit in [lib, *units] for p in children(unit, "pin")]
    verify(len(pins) == 1, "ground_pin_count")
    pin = pins[0]
    verify(pin[1] == Symbol("power_in"), "ground_pin_kind")
    # In KiCad 10 the global net comes from Value. A blank name is normal.
    # Keep a visible contradiction separate from a structural error.
    scope(value(pin, "name", "") in ("", "~", "GND"), "ground_pin_name_conflict")
    number = value(pin, "number")
    verify(type(number) is str and bool(number.strip()), "ground_pin_number")
    attached = children(obj, "pin")
    verify(len(attached) == 1 and attached[0][1] == number, "ground_pin_binding")
    terminals = base._parts(obj, libs)
    verify(set(terminals) == {number}, "ground_unit")
    return terminals[number]


def _project(sch):
    """Return a shallow AST view for the existing single-sheet net reader.

    Retain the exact library key in the private marker so an instance cannot
    change libraries unnoticed. Keep definitions intact. The reader already
    understands a global GND contact at the origin of such a marker.
    """
    libs = base.libraries(sch)
    view, grounds, ordinary, other_power = [], [], [], Counter()
    refs = set()
    for obj in sch:
        if not isinstance(obj, list) or not obj or base.tag(obj) != "symbol":
            view.append(obj)
            continue
        key = value(obj, "lib_id", "")
        lib = libs.get(key)
        props = properties(obj)
        spec = properties(lib) if lib is not None else {}
        named = "GND" in (props.get("Value"), spec.get("Value"), key.rsplit(":", 1)[-1])
        # An ordinary legacy test pad may have Value=GND. Its name cannot
        # make it a supply. A newly introduced unaccounted part is still
        # rejected by the frozen symbol/PCB reconciliation.
        claims_power = (
            base._power(obj)
            or props.get("Reference", "").startswith("#")
            or spec.get("Reference", "").startswith("#")
            or (lib is not None and children(lib, "power"))
        )
        if not (named and claims_power):
            view.append(obj)
            if base._power(obj):
                other_power[base.symbol_key(obj)] += 1
            else:
                ordinary.append(obj)
            continue

        pin = _ground_pin(obj, lib, libs)
        ref = props["Reference"]
        verify(ref not in refs, "ground_duplicate_reference")
        refs.add(ref)
        grounds.append(pin)
        # Only the already proven marker is projected. Preserve the original
        # pose in the key to keep the frozen reader's old-symbol comparison.
        marker = f"power:{(key, base.at(obj))!r}:GND"
        alias = list(obj)
        alias[alias.index(one(obj, "lib_id"))] = [Symbol("lib_id"), marker]
        alias[alias.index(one(obj, "at"))] = [Symbol("at"), pin[0] / 1e6, pin[1] / 1e6]
        view.append(alias)
    return view, grounds, ordinary, other_power


def _contacts(sch, grounds, ordinary, legacy, newparts):
    """Check contact before global names can join disjoint ground symbols."""
    if not grounds:
        return
    libs = base.libraries(sch)
    known = {(f["ref"], p["number"]): p["net"] for f in legacy for p in f["pads"] if p["net"]}
    old_refs = {k[0] for k in known}
    terminals, original = set(), []
    # Existing supply markers are not ordinary PCB pads. Include their actual
    # pin locations in the local conflict test even if they have no footprint.
    for obj in children(sch, "symbol"):
        lib = libs.get(value(obj, "lib_id"))
        if lib is not None and children(lib, "power"):
            name = properties(obj).get("Value")
            if name != "GND":
                for point in base._parts(obj, libs).values():
                    original.append((point, name))
    for obj in ordinary:
        ref = properties(obj).get("Reference")
        if ref in newparts or ref in old_refs:
            for num, point in base._parts(obj, libs).items():
                if ref in newparts or (ref, num) in known:
                    terminals.add(point)
                if (ref, num) in known:
                    original.append((point, known[ref, num]))
    labels = [
        (base.at(label)[:2], str(label[1]))
        for kind in ("label", "global_label", "hierarchical_label")
        for label in children(sch, kind)
    ]
    blocked = {base.at(obj)[:2] for obj in children(sch, "no_connect")}
    wires = base._wires(sch)
    points = set(grounds) | terminals | blocked | {p for p, _ in labels}
    points.update(p for p, _ in original)
    points.update(p for wire in wires for p in wire)
    points.update(base.at(j)[:2] for j in children(sch, "junction"))
    join = base.Join()
    for a, b in wires:
        for p in points:
            if base.on_segment(p, a, b):
                join.link(a, p)
    roots = {join.get(p) for p in grounds}
    verify(roots <= {join.get(p) for p in terminals}, "ground_dangling")
    verify(roots.isdisjoint(join.get(p) for p in blocked), "ground_no_connect")
    for point, name in labels + original:
        verify(join.get(point) not in roots or name == "GND", "ground_conflict")


def verify_schematic(old, new, rename, legacy, newparts):
    """Drop-in pure schematic check using the frozen check's parsed arguments."""
    prev, _, _, previous_power = _project(old)
    curr, grounds, ordinary, current_power = _project(new)
    verify(previous_power == current_power, "other_power_changed")
    _contacts(new, grounds, ordinary, legacy, newparts)
    base.verify_schematic(prev, curr, rename, legacy, newparts)


def _check(before, after, paths, job):
    a, b = (base.board_index(base.tree(d[paths["pcb"]], "kicad_pcb"))[0] for d in (before, after))
    nets, rename, extra = base.old_parts(a, b)
    sources = base.anchors(job, a, nets)
    parts, _ = base.new_parts(
        extra, base.bill(after["monitor-bom.csv"]), sources, set(nets.values())
    )
    old, new = (base.tree(d[paths["schematic"]], "kicad_sch") for d in (before, after))
    verify_schematic(old, new, rename, [f for f in b if f not in extra], parts)


def judge(before, after, paths, job):
    """Preserve all other outcomes and the original tri-state result format."""
    result = base.judge(before, after, paths, job)
    checks, issues = result["checks"], result["issues"]
    if "schematic" not in checks:
        return result
    # Frozen run() appends one issue per non-True check in insertion order.
    failed = [k for k, v in checks.items() if v is not True]
    if len(issues) != len(failed):
        raise RuntimeError("unexpected second reader issue format")
    reasons = dict(zip(failed, issues, strict=True))
    reasons.pop("schematic", None)
    try:
        _check(before, after, paths, job)
    except (base.Uncertain, base.Rejected) as exc:
        checks["schematic"] = False if isinstance(exc, base.Rejected) else None
        reasons["schematic"] = str(exc)
    except Exception:  # noqa: BLE001 - an unknown parser result cannot certify the delivery.
        checks["schematic"] = None
        reasons["schematic"] = "unsupported_ground_schematic"
    else:
        checks["schematic"] = True
    result["issues"] = [reasons[k] for k in checks if k in reasons]
    status = (
        "fail" if False in checks.values() else "unresolved" if None in checks.values() else "pass"
    )
    result["status"] = status
    result["passed"] = {"pass": True, "fail": False, "unresolved": None}[status]
    result["limits"].append(
        "Embedded global GND only. Physical schematic contact is required before name merging."
    )
    return result
