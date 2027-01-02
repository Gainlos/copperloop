"""Repair either one open or the new passive values, leaving the tap and layout fixed."""

import json
from itertools import product

import numpy as np

from ..blind.workorder import canonical
from ..engineering.rail import buy, margin, sweep
from ..expansion.physical import parse as parse_patch
from .copper import bridge
from .edit import Edit

PARTS = ("R3", "C3")
MIN_MARGIN = 1e-6
STEPS = (8, 16)


def _reserve(req, tap, options, *, full):
    # A positive reserve must survive the observed change with halved step size.
    # This screens uncertain numerical boundaries without certifying convergence.
    low = np.full(len(options), np.inf)
    coarse = sweep(req, tap, options, full=full, steps=STEPS[0])
    fine = sweep(req, tap, options, full=full, steps=STEPS[1])
    for (key, probe, left), (event, other, right) in zip(coarse, fine, strict=True):
        if (key, probe) != (event, other):
            raise ValueError("probe_order")
        gap = abs(left - right) / (probe["high"] - probe["low"])
        robust = np.minimum(margin(probe, left), margin(probe, right)) - gap
        low = np.minimum(low, robust.min(axis=1))
    return [float(v) for v in low]


def select(req, patch):
    tap = patch["netlist"]["R3"][0]
    base = req["existing"]["bom"]
    current = base | patch["bom"]
    stats = dict(
        tap=tap,
        original_cents=buy(req, current)["cents"],
        lot=req["lot"],
        considered=0,
        affordable_in_stock=0,
        nominal_screened=0,
        full_screened=0,
    )
    groups = {1: [], 2: []}
    for r, c in product(*(req["new_stock"][ref] for ref in PARTS)):
        bom = base | dict(R3=r, C3=c)
        count = sum(bom[k] != current[k] for k in PARTS)
        if not count:
            continue
        stats["considered"] += 1
        quote = buy(req, bom)
        if quote["affordable"] and not quote["shortage"]:
            groups[count].append(bom)
            stats["affordable_in_stock"] += 1
    for count, options in groups.items():
        if not options:
            continue
        stats["nominal_screened"] += len(options)
        nominal = _reserve(req, tap, options, full=False)
        viable = [bom for v, bom in zip(nominal, options, strict=True) if v > MIN_MARGIN]
        if not viable:
            continue
        stats["full_screened"] += len(viable)
        reserve = _reserve(req, tap, viable, full=True)
        eligible = [
            (-round(v, 10), buy(req, bom)["cents"], bom["R3"], bom["C3"])
            for v, bom in zip(reserve, viable, strict=True)
            if np.isfinite(v) and v > MIN_MARGIN
        ]
        if eligible:
            smallest, cents, r, c = min(eligible)
            stats.update(
                changed_parts=count,
                unit_cents=cents,
                robust_options=len(eligible),
                reserve=-smallest,
                delta_cents=cents - stats["original_cents"],
            )
            return dict(R3=r, C3=c), stats
    return None, stats


def _edit(patch, new, method, reason, cost):
    data = canonical(new)
    if len(data) > 32768:
        data = json.dumps(new, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > 32768:
        return Edit(method, "patch_size_limit", cost=cost)
    saved = parse_patch(data)
    if method == "bridge_open":
        old = patch["tracks"]
        if saved != patch | {"tracks": [*old, saved["tracks"][-1]]}:
            raise ValueError("unexpected_route_edit")
        changes = [dict(path=f"tracks[{len(old)}]", before=None, after=saved["tracks"][-1])]
    else:
        if saved != patch | {"bom": saved["bom"]}:
            raise ValueError("unexpected_part_edit")
        changes = [
            dict(path=f"bom.{k}", before=patch["bom"][k], after=saved["bom"][k])
            for k in PARTS
            if patch["bom"][k] != saved["bom"][k]
        ]
    if not changes:
        raise ValueError("empty_repair")
    return Edit(method, reason, {"patch.json": data}, changes, cost)


def revise(req, source, before):
    patch = parse_patch(source["patch.json"])
    if not patch:
        return Edit("inspect", "requires_new_design")
    issues = set(before["issues"])
    if issues == {"opens"} and before["reports"]["opens"] == 1:
        track, stats = bridge(req, patch)
        if track is None:
            return Edit("bridge_open", "no_safe_single_bridge", cost=stats)
        new = patch | {"tracks": [*patch["tracks"], track]}
        return _edit(patch, new, "bridge_open", "one_disconnected_net", stats)
    failed = {item["id"] for item in before["requirements"] if item["outside"]}
    if (
        not issues
        or before["electrical_scope"] != "public_estimate"
        or not issues <= failed | {"stock", "cost"}
        or not all(before["checks"].values())
    ):
        return Edit("inspect", "unsupported_project_fault")
    bom, stats = select(req, patch)
    if bom is None:
        return Edit("retune_passives", "no_robust_pair_at_existing_tap", cost=stats)
    return _edit(
        patch, patch | {"bom": bom}, "retune_passives", "public_window_or_purchase_failure", stats
    )
