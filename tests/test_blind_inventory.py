import csv
import io

from copperloop.blind.inventory import export_bom, purchase


def _rows(bom: dict[str, str], place: dict[str, list]) -> list[list[str]]:
    raw = export_bom(bom, place)
    return list(csv.reader(io.StringIO(raw.decode("ascii"), newline="")))


def test_export_bom_uses_fixed_ascii_lf_header() -> None:
    raw = export_bom({"R2": "10k"}, {"R2": [4, 8, "H"]})

    assert raw.isascii()
    assert b"\r" not in raw
    assert raw.startswith(b"reference,stock_label,footprint,quantity\n")
    assert raw.endswith(b"\n")


def test_export_bom_sorts_rows_and_applies_orientation() -> None:
    bom = {"R2": "10k", "C1": "10n", "R10": "1k"}
    place = {
        "R2": [4, 8, "H"],
        "C1": [1, 2, "V"],
        "R10": [0, 0, "V"],
    }

    rows = _rows(bom, place)

    assert rows[0] == ["reference", "stock_label", "footprint", "quantity"]
    assert rows[1:] == [
        ["C1", "10n", "CL:C-V", "1"],
        ["J1", "PORT", "CL:J-V", "1"],
        ["J2", "PORT", "CL:J-V", "1"],
        ["J3", "PORT", "CL:J-V", "1"],
        ["R10", "1k", "CL:R-V", "1"],
        ["R2", "10k", "CL:R-H", "1"],
    ]


def test_export_bom_is_deterministic_across_bom_order() -> None:
    place = {"R2": [4, 8, "H"], "C1": [1, 2, "V"]}

    first = export_bom({"R2": "10k", "C1": "10n"}, place)
    second = export_bom({"C1": "10n", "R2": "10k"}, place)

    assert first == second


def test_purchase_returns_exact_fields_and_counts_cost() -> None:
    result = purchase({"R1": "10k", "R2": "10k", "C1": "10n"})

    assert result == {
        "unit_cents": 7,
        "lot": 50,
        "shortage": {},
        "within_budget": True,
    }
    assert type(result["unit_cents"]) is int
    assert type(result["lot"]) is int
    assert type(result["within_budget"]) is bool


def test_purchase_excludes_fixed_ports() -> None:
    bom = {
        "J1": "PORT",
        "R1": "10k",
        "J2": "PORT",
        "C1": "10n",
        "J3": "PORT",
    }

    result = purchase(bom)

    assert result == {
        "unit_cents": 5,
        "lot": 50,
        "shortage": {},
        "within_budget": True,
    }


def test_purchase_resistor_stock_boundary_per_label() -> None:
    at_boundary = purchase({f"R{i}": "10k" for i in range(1, 4)})
    over_boundary = purchase({f"R{i}": "10k" for i in range(1, 5)})

    assert at_boundary["unit_cents"] == 6
    assert at_boundary["shortage"] == {}
    assert over_boundary["unit_cents"] == 8
    assert over_boundary["shortage"] == {"10k": 50}


def test_purchase_capacitor_stock_boundary_per_label() -> None:
    at_boundary = purchase({f"C{i}": "10n" for i in range(1, 3)})
    over_boundary = purchase({f"C{i}": "10n" for i in range(1, 4)})

    assert at_boundary["unit_cents"] == 6
    assert at_boundary["shortage"] == {}
    assert over_boundary["unit_cents"] == 9
    assert over_boundary["shortage"] == {"10n": 50}


def test_purchase_budget_boundary_at_fourteen_cents() -> None:
    at_boundary = purchase(
        {
            "R1": "1k",
            "R2": "2k",
            "R3": "3k",
            "R4": "4k",
            "C1": "1n",
            "C2": "2n",
        }
    )
    over_boundary = purchase(
        {
            "R1": "1k",
            "R2": "2k",
            "R3": "3k",
            "C1": "1n",
            "C2": "2n",
            "C3": "3n",
        }
    )

    assert at_boundary["unit_cents"] == 14
    assert at_boundary["within_budget"] is True
    assert over_boundary["unit_cents"] == 15
    assert over_boundary["within_budget"] is False
