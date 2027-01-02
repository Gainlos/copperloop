"""Fix one-step proposals without reading any native outcomes or performing candidate lookahead."""

from collections import Counter, defaultdict
from itertools import product

from ..blind.workorder import digest
from ..extension import controls, schema
from ..studio import probe
from ..studio.tools import need
from . import strategies

ARMS = ("keep", "forced", "nominal_nearest", "full_nearest", "nominal", "no_short", "full")
SHORT = {"short_ctrl_gain", "short_ma"}
GATES = tuple(probe.standard()["limits"])
PARTS = ("R101", "C101", "R102")
METRICS = (
    "passing",
    "adjacent_missed",
    "adjacent_short",
    "adjacent_other",
    "far_short",
    "far_other",
)


def population():
    for upper, cap in product(schema.RESISTORS, schema.CAPACITORS):
        yield f"{upper}-{cap}"
        for lower in schema.RESISTORS:
            yield f"{upper}-{cap}-{lower}"


def family(key):
    return "divider" if key.count("-") == 2 else "single"


def draft(key):
    values = key.split("-")
    result = controls.divider() if len(values) == 3 else controls.lowpass()
    slots = dict(zip(PARTS[: len(values)], values, strict=True))
    for p in result["parts"]:
        if p["ref"] in slots:
            p["value"] = slots[p["ref"]]
    return result


def identity(design):
    by_ref = {p["ref"]: p["value"] for p in design["parts"]}
    key = "-".join(by_ref[ref] for ref in PARTS if ref in by_ref)
    need(design == draft(key), "unexpected_edit")
    return key


def plan(mode):
    data = probe.standard()
    if mode == "nominal":
        data["conditions"] = [[100, 1, "nominal"]]
    elif mode == "no_short":
        data["limits"] = {k: v for k, v in data["limits"].items() if k not in SHORT}
    else:
        need(mode == "full", "unknown_self_test")
    return data


def masks(report):
    # Three hex digits represent the nine failed gates of one condition.
    need(
        not report["errors"] and all(not r["unresolved"] for r in report["rows"]),
        "unsupported_probe",
    )
    return [sum(1 << GATES.index(k) for k in r["failed"]) for r in report["rows"]]


def measure(key):
    design = draft(key)
    sets = {k: probe.run(design, plan(k)) for k in ("nominal", "no_short", "full")}
    full = masks(sets["full"])
    strip = sum(1 << GATES.index(k) for k in SHORT)
    need(
        len(full) == 9
        and masks(sets["nominal"]) == full[-1:]
        and masks(sets["no_short"]) == [m & ~strip for m in full],
        "plan_disagreement",
    )
    encoded = "".join(f"{m:03x}" for m in full)
    actions = choices(key, sets)
    need(actions == choices(key, feedback(encoded)), "gate_replay")
    return encoded


def feedback(encoded):
    # Reconstruct just the gates seen by each policy. No voltages or times are inferred.
    need(isinstance(encoded, str) and len(encoded) == 27, "gate_count")
    values = [int(encoded[i : i + 3], 16) for i in range(0, 27, 3)]
    need(
        all(0 <= x < 2 ** len(GATES) for x in values)
        and encoded == "".join(f"{m:03x}" for m in values),
        "gate_range",
    )
    results = {}
    for k in ("nominal", "no_short", "full"):
        settings = plan(k)
        limits = settings["limits"]
        rows = [
            dict(
                condition=condition,
                failed=[g for i, g in enumerate(GATES) if g in limits and mask & (1 << i)],
                unresolved=[],
            )
            for condition, mask in zip(
                settings["conditions"], values[-1:] if k == "nominal" else values, strict=True
            )
        ]
        good = not any(row["failed"] for row in rows)
        results[k] = dict(
            limits=limits,
            rows=rows,
            status="issues" if not good else "clean" if k == "full" else "incomplete",
            checks_passed=good,
            errors=[],
        )
    return results


def choices(key, sets):
    design = draft(key)
    moves = {identity(d) for d in strategies.variations(design)}
    out = {}
    for arm in ARMS:
        report = None
        if arm == "keep":
            strategy = "keep"
        elif arm == "forced":
            strategy = "nearest"
        elif arm.endswith("_nearest"):
            strategy = "keep" if sets[arm.split("_")[0]]["checks_passed"] else "nearest"
        else:
            strategy = "diagnose"
            report = sets[arm]
        change = strategies.choose(design, strategy, report)
        target = identity(change["design"])
        need(target == key or target in moves, "edit_budget")
        out[arm] = target
    return out


def stratum(key, reports, clean):
    if key in clean:
        return "passing"
    fault = any(SHORT.intersection(row["failed"]) for row in reports["full"]["rows"])
    if any(identity(d) in clean for d in strategies.variations(draft(key))):
        if reports["nominal"]["checks_passed"]:
            return "adjacent_missed"
        return "adjacent_short" if fault else "adjacent_other"
    return "far_short" if fault else "far_other"


def allocate(encoded, salt):
    keys = list(population())
    need(len(keys) == 4284 and set(keys) == encoded.keys(), "incomplete_grid")
    clean = {k for k, v in encoded.items() if v == "0" * 27}
    groups = defaultdict(list)
    moves = {}
    counts = defaultdict(Counter)
    for key in keys:
        reports = feedback(encoded[key])
        kind = family(key)
        group = stratum(key, reports, clean)
        groups[kind + "/" + group].append(key)
        destinations = choices(key, reports)
        moves[key] = destinations
        count = counts[kind]
        count["total"] += 1
        count["clean"] += int(key in clean)
        count["nominal_misses"] += int(key not in clean and reports["nominal"]["checks_passed"])
        count["reachable"] += int(group.startswith("adjacent"))
        for arm, target in destinations.items():
            count[arm + "/edit"] += int(key != target)
            count[arm + "/pass"] += int(target in clean)
            count[arm + "/repair"] += int(key not in clean and target in clean)
            count[arm + "/damage"] += int(key in clean and target not in clean)
    need(len(groups) == 12 and all(len(g) >= 2 for g in groups.values()), "sparse_grid")
    groups = {
        group: dict(
            size=len(keys),
            selected=sorted(keys, key=lambda k: digest((salt + "/" + k).encode()))[:2],
        )
        for group, keys in sorted(groups.items())
    }
    selected = {key: moves[key] for row in groups.values() for key in row["selected"]}
    return dict(grid={k: dict(v) for k, v in counts.items()}, groups=groups, selected=selected)
