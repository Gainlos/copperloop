"""K01 joint feasibility with a minimum number of touched lots and linked fields."""

from itertools import product

from ..engineering.led import _load, _lot, _purchase
from .edit import Edit

LOCAL = {"coverage", "polarity", "height", "on", "rating", "off", "fault", "power"}


def _affected(orders, issues):
    eligible = set()
    for issue in issues:
        head, _, key = issue.partition(".")
        if issue == "budget":
            eligible.update(orders)
        elif head == "stock" and key:
            eligible.update(k for k, (sku, _) in orders.items() if sku == key)
        elif head in orders and key in LOCAL:
            eligible.add(head)
        else:
            return set()
    return eligible


def _distance(old, new):
    touched = sum(a != b for a, b in zip(old, new, strict=True))
    sku = sum(a[0] != b[0] for a, b in zip(old, new, strict=True))
    rotations = [abs(a[1] - b[1]) for a, b in zip(old, new, strict=True)]
    angles = sum(d != 0 for d in rotations)
    return touched, sku + angles, sku, sum(min(d, 360 - d) for d in rotations)


def _cell(raw, old, new):
    old, new = str(old).encode("ascii"), str(new).encode("ascii")
    if raw == old:
        return new
    if raw == b'"' + old + b'"':
        return b'"' + new + b'"'
    raise ValueError("unexpected_csv_cell")


def _replace(table, original, revised, *, placement):
    # Public K01 uses ASCII identifiers without embedded commas, quotes or newlines.
    # Preserve line order, quoting, the quantity and every unrelated byte.
    header, *rows = table.splitlines(keepends=True)
    output = [header]
    seen = set()
    for row in rows:
        body = row.rstrip(b"\r\n")
        columns = body.split(b",")
        key = columns[0].strip(b'"').decode("ascii")
        if key in seen or key not in original or len(columns) != 4:
            raise ValueError("unexpected_csv_row")
        seen.add(key)
        old, new = original[key], revised[key]
        columns[2] = _cell(columns[2], old[0], new[0])
        if placement:
            columns[3] = _cell(columns[3], old[1], new[1])
        output.append(b",".join(columns) + row[len(body) :])
    if seen != original.keys():
        raise ValueError("missing_lot")
    return b"".join(output)


def revise(folder, source, before):
    req, facts = _load(folder)
    keys = sorted(req["boards"])
    orders = {key: (row["sku"], row["clockwise_deg"]) for key, row in before["lots"].items()}
    eligible = _affected(orders, before["issues"])
    if not eligible:
        return Edit("inspect", "unsupported_order_fault")
    stats = dict(
        eligible_lots=sorted(eligible),
        original_cents=before["cost_cents"],
        options_tested=0,
        orders_tested=0,
        feasible_orders=0,
    )
    domains = []
    for key in keys:
        if key not in eligible:
            domains.append([orders[key]])
            continue
        lot = []
        for sku, angle in product(sorted(req["catalogue"]), sorted(set(req["angles"]))):
            stats["options_tested"] += 1
            checks = _lot(req, key, facts, sku, angle)["tests"]
            if all(checks.values()):
                lot.append((sku, angle))
        if not lot:
            return Edit("revise_order", "no_compatible_local_part", cost=stats)
        domains.append(lot)
    best = None
    old = tuple(orders[key] for key in keys)
    for choices in product(*domains):
        stats["orders_tested"] += 1
        cents, problems = _purchase(req, choices)
        if problems:
            continue
        stats["feasible_orders"] += 1
        score = (*_distance(old, choices), cents, choices)
        if best is None or score < best:
            best = score
    if best is None:
        return Edit("revise_order", "no_local_allocation", cost=stats)
    lots, fields, sku, degrees, cents, choices = best
    revised = dict(zip(keys, choices, strict=True))
    changes = [
        dict(path=f"{key}.{field}", before=orders[key][i], after=revised[key][i])
        for key in keys
        for i, field in enumerate(("sku", "clockwise_deg"))
        if orders[key][i] != revised[key][i]
    ]
    if not changes or any(orders[k] != revised[k] for k in orders.keys() - eligible):
        raise ValueError("unexpected_assignment_change")
    candidate = {
        name: _replace(table, orders, revised, placement=name == "placements.csv")
        for name, table in source.items()
    }
    stats.update(
        changed_lots=lots,
        changed_fields=fields,
        changed_csv_cells=fields + sku,
        rotation_degrees=degrees,
        order_cents=cents,
        delta_cents=cents - stats["original_cents"],
    )
    return Edit("revise_order", "minimum_change_feasible_order", candidate, changes, stats)
