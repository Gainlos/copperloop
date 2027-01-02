"""Read the engineering facts without inferring procurement eligibility."""

from ..blind.workorder import parse
from ..suite.pack import require
from . import project


def items(folder):
    data = parse((folder / "components.json").read_bytes())
    part = data["project"]
    require(
        part["id"] == project.ID
        and part["footprint"] == project.LAND
        and part["commit"] == project.COMMIT
        and part["circuit"] == project.CIRCUIT,
        "component_context",
    )
    table = {}
    for c in data["components"]:
        mpn = c["mpn"]
        require(
            mpn not in table
            and str(c["package_eia"]) == "0805"
            and c["rated_vdc"] >= 3.3
            and c["dielectric"] == "X7R",
            "package_rating",
        )
        require(
            c["nominal_nf"] == round(c["nominal_uf"] * 1000) and 0.1 <= c["nominal_uf"] <= 5,
            "capacitance",
        )
        require(
            c["manufacturer_spec_url"].startswith("https://")
            and c["procurement_verified"] is False
            and c["guaranteed_effective_interval_uf"] is None,
            "missing_evidence_limit",
        )
        table[mpn] = dict(
            mpn=mpn,
            value=f"{c['nominal_uf']:g}u",
            uf=c["nominal_uf"],
            manufacturer=c["manufacturer"].split(" (")[0],
            lifecycle=c["manufacturer_status"],
            distributor=c["distributor_status"],
        )
    require(len(table) == 8 and len({c["uf"] for c in table.values()}) == 7, "catalogue_roster")
    return table
