import csv
import io

FIXED_PORTS = ("J1", "J2", "J3")
LOT = 50
BUDGET_CENTS = 14
RESISTOR_COST_CENTS = 2
CAPACITOR_COST_CENTS = 3
RESISTOR_STOCK = 150
CAPACITOR_STOCK = 100


def _component_type(reference: str) -> str:
    return reference[0]


def export_bom(bom: dict[str, str], place: dict[str, list]) -> bytes:
    rows = []
    for reference, stock_label in bom.items():
        kind = _component_type(reference)
        orientation = place[reference][-1]
        rows.append([reference, stock_label, f"CL:{kind}-{orientation}", 1])

    for reference in FIXED_PORTS:
        rows.append([reference, "PORT", "CL:J-V", 1])

    rows.sort(key=lambda row: row[0])

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["reference", "stock_label", "footprint", "quantity"])
    writer.writerows(rows)
    return buffer.getvalue().encode("ascii")


def purchase(bom: dict[str, str]) -> dict:
    counts: dict[str, int] = {}
    stock: dict[str, int] = {}
    unit_cents = 0

    for reference, stock_label in bom.items():
        if reference in FIXED_PORTS:
            continue

        if reference.startswith("R"):
            unit_cents += RESISTOR_COST_CENTS
            label_stock = RESISTOR_STOCK
        elif reference.startswith("C"):
            unit_cents += CAPACITOR_COST_CENTS
            label_stock = CAPACITOR_STOCK
        else:
            continue

        counts[stock_label] = counts.get(stock_label, 0) + 1
        stock[stock_label] = label_stock

    shortage: dict[str, int] = {}
    for label in sorted(counts):
        missing = counts[label] * LOT - stock[label]
        if missing > 0:
            shortage[label] = missing

    return {
        "unit_cents": unit_cents,
        "lot": LOT,
        "shortage": shortage,
        "within_budget": unit_cents <= BUDGET_CENTS,
    }
