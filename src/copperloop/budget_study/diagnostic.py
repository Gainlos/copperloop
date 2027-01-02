"""Offline sensitivity analysis for AC decks that fail the frozen warning policy.

No circuit, modified measurement or inferred answer is returned to a participant.
"""

import math
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from ..blind import ac, grade, kit, vault
from ..blind.workorder import digest, parse
from ..blind_study import verify
from ..blind_study.admission import write
from ..design.contract import decode
from ..functional import spice

SHUNTS = (10**12, 10**13)


def floating(nets):
    # The three terminal voltages have external sources or resistive loads.
    reached = {"GND", "VIN", "OUT", "A"}
    for _ in nets:
        for ref, ends in nets.items():
            if ref.startswith("R") and reached.intersection(ends):
                reached.update(ends)
    return sorted({pin for pair in nets.values() for pin in pair} - reached)


def stabilized(deck, nodes, ohms):
    """Add a small diagnostic DC path on each independent corner replica."""
    prefix, actions = deck.split(".control\n")
    copies = sorted(set(re.findall(r"(?m)^Vvin(_\d+_\d+) ", prefix)))
    if not copies or not nodes or not set(nodes) <= {"B"} or ohms not in SHUNTS:
        raise ValueError("invalid_diagnostic_deck")
    resistors = "".join(
        f"Raudit{n}{suffix} {n.lower()}{suffix} 0 {ohms}\n" for n in nodes for suffix in copies
    )
    return prefix + resistors + ".control\n" + actions


def simulate(text):
    with TemporaryDirectory() as tmp:
        location = Path(tmp)
        (location / "check.cir").write_text(text, encoding="ascii")
        return spice._run("-n", "-b", "check.cir", folder=location)


def compare(values, queries):
    if set(values) != set(queries) or not values:
        raise ValueError("measurement_set")
    deviations = []
    crossings = outside = 0
    for key, (_, _, _, lo, hi, reference) in queries.items():
        val = values[key]
        if not math.isfinite(val) or not math.isfinite(reference):
            raise ValueError("nonfinite_measurement")
        deviations.append(abs(val - reference))
        outside += int(not lo <= val <= hi)
        crossings += int((lo <= val <= hi) != (lo <= reference <= hi))
    return dict(
        points=len(values), outside=outside, crossings=crossings, max_abs_delta=max(deviations)
    )


def diagnose(task, nets, bom, folder):
    deck, queries = ac.deck(task, nets, bom)
    if (folder / "ac.cir").read_bytes() != deck.encode("ascii"):
        raise ValueError("deck_drift")
    fresh = simulate(deck)
    logs = [(folder / "ac.log").read_text(), fresh]
    for log in logs:
        try:
            spice.observations(log, queries)
        except spice.SimulatorError as exc:
            if str(exc) != "ngspice_diagnostic":
                raise
        else:
            raise ValueError("diagnostic_did_not_recur")
    nodes = floating(nets)
    result = dict(
        repeated=True,
        dc_floating=bool(nodes),
        singular=all("singular matrix" in s.lower() for s in logs),
        checks=[],
    )
    if nodes and result["singular"]:
        for ohms in SHUNTS:
            log = simulate(stabilized(deck, nodes, ohms))
            try:
                values = spice.observations(log, queries)
            except spice.SimulatorError:
                result["checks"].append(dict(ohms=ohms, clean=False))
            else:
                result["checks"].append(dict(ohms=ohms, clean=True, **compare(values, queries)))
    return result


def audit(kits, grades, summary, out):
    raw = summary.read_bytes()
    if raw != (grades / "summary.json").read_bytes():
        raise ValueError("different_grades")
    engines = grade.engines()
    items = []
    for row in parse(raw)["trials"]:
        if row["status"] != "runtime_error" or not row["native"]:
            continue
        if not re.fullmatch(r"[sb]\d{2}", row["id"]) or row["product"] not in vault.IDS:
            raise ValueError("unknown_identity")
        folder = grades / row["id"]
        record = parse((folder / "grade.json").read_bytes())
        task = vault.read_task(kits / row["product"])
        if (
            record["kit"] != row["kit"]
            or kit.bundle_id(task) != row["kit"]
            or record["submitted"] != row["submitted"]
            or verify.verdict(record) != row["native"]
            or grade.hashes(folder) != record["artifacts"]
        ):
            raise ValueError("different_evidence")
        item = dict(id=row["id"], diagnostic=None)
        if record.get("reason") == "ngspice_diagnostic":
            raw_design = (folder / "design.json").read_bytes()
            if digest(raw_design) != row["submitted"]["design.json"]:
                raise ValueError("source_changed")
            _, gates, nets, bom = grade.inspect(decode(raw_design, stock=kit.VALUES), folder)
            if gates != row["native"]["gates"]:
                raise ValueError("native_changed")
            item["diagnostic"] = diagnose(task, nets, bom, folder)
        items.append(item)
    write(
        out,
        dict(
            source=digest(raw),
            engines=engines,
            items=items,
            implementation=digest(Path(__file__).read_bytes()),
            scoring_effect="none",
        ),
    )
